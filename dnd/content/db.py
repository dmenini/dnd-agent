"""The content database: all collections, reference validation and a content version."""

import hashlib
import json
import re
from collections.abc import Callable, Iterator, Mapping
from typing import Any, Self, get_args

from pydantic import BaseModel, Field, model_validator
from pydantic.fields import FieldInfo

from dnd.content.schema.common import ContentModel, Expr
from dnd.content.schema.conditions import ConditionDef
from dnd.content.schema.creatures import (
    ABILITIES,
    STANDARD_ARRAY,
    CharacterDef,
    ClassDef,
    CreationDef,
    FeatureDef,
    MonsterDef,
    PackageDef,
    SpellPicks,
    SubclassDef,
)
from dnd.content.schema.effects import DamageEffect, summon_effects
from dnd.content.schema.encounters import EncounterDef, MapDef
from dnd.content.schema.items import ArmorDef, ConsumableDef, WeaponDef
from dnd.content.schema.spells import SpellDef
from dnd.content.schema.triggers import TriggerDef

CONDITION_REFERENCE_TYPES = ("self_has_condition", "target_has_condition", "apply_condition")
CONDITION_LIST_REFERENCE_TYPES = ("remove_condition",)
_ATTACK_HOOK = "made_attack"
_DAMAGE_VARIABLE = re.compile(r"\bdamage\b")


class ContentError(ValueError):
    """Raised for invalid content files or broken references."""


class ContentDB(ContentModel):
    weapons: dict[str, WeaponDef] = Field(default={}, description="Weapons by id")
    armor: dict[str, ArmorDef] = Field(default={}, description="Armor and shields by id")
    consumables: dict[str, ConsumableDef] = Field(default={}, description="Consumables by id")
    conditions: dict[str, ConditionDef] = Field(default={}, description="Conditions by id")
    spells: dict[str, SpellDef] = Field(default={}, description="Spells by id")
    monsters: dict[str, MonsterDef] = Field(default={}, description="Monsters by id")
    classes: dict[str, ClassDef] = Field(default={}, description="Classes by id")
    subclasses: dict[str, SubclassDef] = Field(default={}, description="Subclasses by id")
    characters: dict[str, CharacterDef] = Field(default={}, description="Premade characters by id")
    maps: dict[str, MapDef] = Field(default={}, description="Maps by id")
    encounters: dict[str, EncounterDef] = Field(default={}, description="Encounters by id")
    version: str = Field(default="", description="First 12 hex chars of the sha256 of all collections")

    @model_validator(mode="after")
    def _compute_version(self) -> Self:
        object.__setattr__(self, "version", self._content_hash())  # the model is frozen
        return self

    def _content_hash(self) -> str:
        dump = self.model_dump(mode="json", exclude={"version"})
        canonical = json.dumps(dump, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode()).hexdigest()[:12]

    def extend(self, **collections: Mapping[str, BaseModel]) -> Self:
        """Return a new DB with entries added or replaced. The result is validated."""
        merged: dict[str, Any] = {name: dict(getattr(self, name)) for name in self._collection_names()}
        for name, entries in collections.items():
            if name not in merged:
                msg = f"unknown collection '{name}'"
                raise ContentError(msg)
            merged[name].update(entries)
        extended = type(self)(**merged)
        extended.validate_references()
        return extended

    @classmethod
    def _collection_names(cls) -> list[str]:
        return [name for name in cls.model_fields if name != "version"]

    def validate_references(self) -> None:
        problems = list(self._problems())
        if problems:
            raise ContentError("\n".join(problems))

    def _problems(self) -> Iterator[str]:
        yield from self._condition_problems()
        yield from self._damage_variable_problems()
        yield from self._weapon_damage_problems()
        yield from self._character_problems()
        yield from self._subclass_problems()
        yield from self._class_problems()
        yield from self._encounter_problems()
        yield from self._summon_problems()

    def _summon_problems(self) -> Iterator[str]:
        for spell in self.spells.values():
            for summon in summon_effects(spell.effects):
                if summon.monster not in self.monsters:
                    yield f"spells.{spell.id}: summon: unknown monster '{summon.monster}'"
        for name in self._collection_names():
            for entry_id, entry in getattr(self, name).items():
                dumped = entry.model_dump(mode="json")
                if name == "spells":  # the one place a summon may be: the top level of a spell's effects
                    dumped["effects"] = [None if effect["type"] == "summon" else effect for effect in dumped["effects"]]
                for path in _summon_paths(dumped, ""):
                    yield f"{name}.{entry_id}: {path}: a summon effect is allowed only at the top of a spell's effects"

    def _condition_problems(self) -> Iterator[str]:
        for name in self._collection_names():
            for entry_id, entry in getattr(self, name).items():
                dumped = entry.model_dump(mode="json")
                for path, reference in _condition_references(dumped, ""):
                    if reference not in self.conditions:
                        yield f"{name}.{entry_id}: {path}: unknown condition '{reference}'"

    def _damage_variable_problems(self) -> Iterator[str]:
        for name in self._collection_names():
            for entry_id, entry in getattr(self, name).items():
                for path in _damage_variable_paths(entry, ""):
                    yield f"{name}.{entry_id}: {path}: the variable 'damage' is allowed only in trigger effects"

    def _weapon_damage_problems(self) -> Iterator[str]:
        for name in self._collection_names():
            for entry_id, entry in getattr(self, name).items():
                for path in _weapon_damage_paths(entry, ""):
                    msg = "the damage type 'weapon' is allowed only in made_attack triggers"
                    yield f"{name}.{entry_id}: {path}: {msg}"

    def _character_problems(self) -> Iterator[str]:
        for character in self.characters.values():
            yield from self._character_problem_iter(character, strict=False)

    def character_problems(self, character: CharacterDef) -> list[str]:
        """All problems of a character, including the strict ones: the subclass against the level and spells outside
        the class's creation list.

        Load-time validation of premade characters skips the strict checks, so a test or an encounter may give a
        premade character any level, subclass or spell. Creation runs this method on every hero it builds.
        """
        return list(self._character_problem_iter(character, strict=True))

    def _character_problem_iter(self, character: CharacterDef, *, strict: bool) -> Iterator[str]:
        prefix = f"characters.{character.id}"
        class_def = self.classes.get(character.class_id)
        if class_def is None:
            yield f"{prefix}: class_id: unknown class '{character.class_id}'"
        subclass = self.subclasses.get(character.subclass_id) if character.subclass_id else None
        if character.subclass_id and subclass is None:
            yield f"{prefix}: subclass_id: unknown subclass '{character.subclass_id}'"
        if character.armor and character.armor not in self.armor:
            yield f"{prefix}: armor: unknown armor '{character.armor}'"
        if character.shield and character.shield not in self.armor:
            yield f"{prefix}: shield: unknown armor '{character.shield}'"
        for index, weapon_id in enumerate(character.weapons):
            if weapon_id not in self.weapons:
                yield f"{prefix}: weapons.{index}: unknown weapon '{weapon_id}'"
        for item_id in character.items:
            if item_id not in self.consumables:
                yield f"{prefix}: items.{item_id}: unknown consumable '{item_id}'"
        yield from self._subclass_choice_problems(character, class_def, subclass, strict=strict)
        yield from self._expertise_problems(character, class_def)
        yield from self._choice_problems(character, class_def, subclass)
        yield from self._spell_problems(character, class_def, strict=strict)

    def _subclass_choice_problems(
        self, character: CharacterDef, class_def: ClassDef | None, subclass: SubclassDef | None, *, strict: bool
    ) -> Iterator[str]:
        prefix = f"characters.{character.id}"
        if class_def is None:
            return
        if subclass is not None and subclass.class_id != class_def.id:
            yield f"{prefix}: subclass_id: subclass of another class '{subclass.id}'"
        if strict and subclass is not None and character.level < class_def.subclass_level:
            yield f"{prefix}: subclass_id: subclass below subclass level {class_def.subclass_level}"
        has_subclasses = any(candidate.class_id == class_def.id for candidate in self.subclasses.values())
        if (
            strict
            and subclass is None
            and not character.subclass_id
            and has_subclasses
            and character.level >= class_def.subclass_level
        ):
            yield f"{prefix}: subclass_id: missing subclass at level {character.level}"

    def _expertise_problems(self, character: CharacterDef, class_def: ClassDef | None) -> Iterator[str]:
        proficient = set(character.skills) | set(class_def.skills if class_def else [])
        for skill in character.expertise:
            if skill not in proficient:
                yield f"characters.{character.id}: expertise: '{skill}' needs proficiency"

    def _spell_problems(self, character: CharacterDef, class_def: ClassDef | None, *, strict: bool) -> Iterator[str]:
        prefix = f"characters.{character.id}"
        known = [
            (index, self.spells[spell_id]) for index, spell_id in enumerate(character.spells) if spell_id in self.spells
        ]
        for index, spell_id in enumerate(character.spells):
            if spell_id not in self.spells:
                yield f"{prefix}: spells.{index}: unknown spell '{spell_id}'"
        if class_def is None or not character.spells:
            return
        if class_def.spellcasting is None:
            yield f"{prefix}: spells: class '{class_def.id}' has no spellcasting"
            return
        pick_options = class_def.creation.spells.options if class_def.creation and class_def.creation.spells else None
        if strict and pick_options is not None:
            for index, spell_id in enumerate(character.spells):
                if spell_id in self.spells and spell_id not in pick_options:
                    yield f"{prefix}: spells.{index}: spell not in class list '{spell_id}'"
        slots = class_def.spellcasting.slots.get(character.level, [])
        highest = max((level for level, count in enumerate(slots, start=1) if count), default=0)
        for index, spell in known:
            if spell.level > highest:
                msg = f"level {spell.level} is above slot level {highest} at character level {character.level}"
                yield f"{prefix}: spells.{index}: spell '{spell.id}' {msg}"

    def _choice_problems(
        self, character: CharacterDef, class_def: ClassDef | None, subclass: SubclassDef | None
    ) -> Iterator[str]:
        prefix = f"characters.{character.id}"
        features = [*(class_def.features if class_def else []), *(subclass.features if subclass else [])]
        options = {feature.id: {option.id for option in feature.options} for feature in features if feature.options}
        for feature in features:
            if feature.options and feature.level <= character.level and feature.id not in character.choices:
                yield f"{prefix}: choices.{feature.id}: missing choice for feature '{feature.id}'"
        for feature_id, option_id in character.choices.items():
            if feature_id not in options:
                yield f"{prefix}: choices.{feature_id}: unknown feature '{feature_id}'"
            elif option_id not in options[feature_id]:
                yield f"{prefix}: choices.{feature_id}: unknown option '{option_id}'"

    def _class_problems(self) -> Iterator[str]:
        for class_def in self.classes.values():
            yield from _replaces_problems(f"classes.{class_def.id}", class_def.features, class_def.features)
            for index, entry in enumerate(class_def.weapon_proficiencies):
                if entry not in ("simple", "martial") and entry not in self.weapons:
                    yield f"classes.{class_def.id}: weapon_proficiencies.{index}: unknown weapon '{entry}'"
            yield from self._creation_problems(class_def)

    def _creation_problems(self, class_def: ClassDef) -> Iterator[str]:
        prefix = f"classes.{class_def.id}: creation"
        creation = class_def.creation
        if creation is None:
            if class_def.spellcasting is not None:
                yield f"{prefix}: class '{class_def.id}' casts spells and has no creation.spells"
            return
        if class_def.spellcasting is not None and creation.spells is None:
            yield f"{prefix}: class '{class_def.id}' casts spells and has no creation.spells"
        yield from _skill_pick_problems(prefix, class_def, creation)
        if sorted(creation.recommended_abilities.values()) != sorted(STANDARD_ARRAY) or set(
            creation.recommended_abilities
        ) != set(ABILITIES):
            yield f"{prefix}.recommended_abilities: not a permutation of the standard array"
        for package in creation.packages:
            yield from self._package_problems(f"{prefix}.packages.{package.id}", class_def, package)
        if creation.spells is not None:
            yield from self._spell_pick_problems(prefix, creation.spells)

    def _package_problems(self, prefix: str, class_def: ClassDef, package: PackageDef) -> Iterator[str]:
        for field, armor_id in (("armor", package.armor), ("shield", package.shield)):
            if armor_id is None:
                continue
            armor = self.armor.get(armor_id)
            if armor is None:
                yield f"{prefix}.{field}: unknown armor '{armor_id}'"
            elif armor.category not in class_def.armor_proficiencies:
                yield f"{prefix}.{field}: the class has no proficiency for '{armor_id}'"
        for weapon_id in package.weapons:
            weapon = self.weapons.get(weapon_id)
            if weapon is None:
                yield f"{prefix}.weapons: unknown weapon '{weapon_id}'"
            elif (
                weapon.category not in class_def.weapon_proficiencies
                and weapon_id not in class_def.weapon_proficiencies
            ):
                yield f"{prefix}.weapons: the class has no proficiency for '{weapon_id}'"
        for item_id in package.items:
            if item_id not in self.consumables:
                yield f"{prefix}.items: unknown item '{item_id}'"

    def _spell_pick_problems(self, prefix: str, picks: SpellPicks) -> Iterator[str]:
        for spell_id in picks.options:
            if spell_id not in self.spells:
                yield f"{prefix}.spells.options: unknown spell '{spell_id}'"
        known = [self.spells[spell_id] for spell_id in picks.options if spell_id in self.spells]
        cantrip_options = sum(1 for spell in known if spell.level == 0)
        leveled_options = sum(1 for spell in known if spell.level == 1)
        for level, count in picks.cantrips.items():
            if count > cantrip_options:
                yield f"{prefix}.spells.cantrips: {count} at level {level} is above the {cantrip_options} options"
        for level, count in picks.known.items():
            if count > leveled_options:
                yield f"{prefix}.spells.known: {count} at level {level} is above the {leveled_options} options"

    def _subclass_problems(self) -> Iterator[str]:
        for subclass in self.subclasses.values():
            if subclass.class_id not in self.classes:
                yield f"subclasses.{subclass.id}: class_id: unknown class '{subclass.class_id}'"
            parent = self.classes.get(subclass.class_id)
            known = [*subclass.features, *(parent.features if parent else [])]
            yield from _replaces_problems(f"subclasses.{subclass.id}", subclass.features, known)

    def _encounter_problems(self) -> Iterator[str]:
        for encounter in self.encounters.values():
            prefix = f"encounters.{encounter.id}"
            map_def = self.maps.get(encounter.map)
            if map_def is None:
                yield f"{prefix}: map: unknown map '{encounter.map}'"
            seen_ids: set[str] = set()
            seen_cells: set[tuple[int, int]] = set()
            for party_index, party in enumerate(encounter.parties):
                for member_index, member in enumerate(party.members):
                    path = f"parties.{party_index}.members.{member_index}"
                    pool = self.characters if member.kind == "character" else self.monsters
                    if member.ref not in pool:
                        yield f"{prefix}: {path}.ref: unknown {member.kind} '{member.ref}'"
                    if member.id in seen_ids:
                        yield f"{prefix}: {path}.id: duplicate member id '{member.id}'"
                    seen_ids.add(member.id)
                    if map_def is not None and not _is_floor(map_def, member.at):
                        yield f"{prefix}: {path}.at: {member.at} is not a floor cell"
                    if member.at in seen_cells:
                        yield f"{prefix}: {path}.at: {member.at} is shared with another member"
                    seen_cells.add(member.at)


def _skill_pick_problems(prefix: str, class_def: ClassDef, creation: CreationDef) -> Iterator[str]:
    for skill in creation.skills.options:
        if skill in class_def.skills:
            yield f"{prefix}.skills.options: '{skill}' is already granted by the class"
    if creation.skills.count > len(creation.skills.options):
        yield f"{prefix}.skills.count: {creation.skills.count} is above the {len(creation.skills.options)} options"
    if creation.expertise > len(class_def.skills) + creation.skills.count:
        yield f"{prefix}.expertise: {creation.expertise} is above the skills a hero can hold"


def _is_floor(map_def: MapDef, cell: tuple[int, int]) -> bool:
    x, y = cell
    return 0 <= y < len(map_def.rows) and 0 <= x < len(map_def.rows[y]) and map_def.rows[y][x] in {".", ","}


def _is_expression(info: FieldInfo) -> bool:
    return Expr in get_args(info.annotation) or any(item in info.metadata for item in get_args(Expr)[1:])


def _walk_paths(
    node: object,
    path: str,
    skip: Callable[[object], bool],
    match: Callable[[object, FieldInfo | None], bool],
    info: FieldInfo | None = None,
) -> Iterator[str]:
    """Yield the path of every node `match` accepts, without entering a node `skip` accepts."""
    if skip(node):
        return
    if match(node, info):
        yield path
    elif isinstance(node, BaseModel):
        for field_name, field_info in type(node).model_fields.items():
            child = f"{path}.{field_name}".lstrip(".")
            yield from _walk_paths(getattr(node, field_name), child, skip, match, field_info)
    elif isinstance(node, list):
        for index, value in enumerate(node):
            yield from _walk_paths(value, f"{path}.{index}".lstrip("."), skip, match)
    elif isinstance(node, dict):
        for key, value in node.items():
            yield from _walk_paths(value, f"{path}.{key}".lstrip("."), skip, match)


def _damage_variable_paths(node: object, path: str) -> Iterator[str]:
    """Yield the path of every expression that uses `damage` outside a trigger. Triggers set it to the damage taken."""

    def uses_damage(value: object, info: FieldInfo | None) -> bool:
        return (
            info is not None
            and _is_expression(info)
            and isinstance(value, str)
            and bool(_DAMAGE_VARIABLE.search(value))
        )

    return _walk_paths(node, path, lambda value: isinstance(value, TriggerDef), uses_damage)


def _replaces_problems(prefix: str, features: list[FeatureDef], known: list[FeatureDef]) -> Iterator[str]:
    known_ids = {feature.id for feature in known}
    for feature in features:
        if feature.replaces is None:
            continue
        if feature.replaces == feature.id:
            yield f"{prefix}: features.{feature.id}: replaces: a feature cannot replace itself"
        elif feature.replaces not in known_ids:
            yield f"{prefix}: features.{feature.id}: replaces: unknown feature '{feature.replaces}'"


def _weapon_damage_paths(node: object, path: str) -> Iterator[str]:
    """Yield the path of every `weapon` damage effect outside a made_attack trigger."""

    def is_weapon_damage(value: object, _info: FieldInfo | None) -> bool:
        return isinstance(value, DamageEffect) and value.damage_type == "weapon"

    def is_attack_trigger(value: object) -> bool:
        return isinstance(value, TriggerDef) and value.on == _ATTACK_HOOK

    return _walk_paths(node, path, is_attack_trigger, is_weapon_damage)


def _own_references(node: dict[str, Any], path: str) -> Iterator[tuple[str, str]]:
    """Yield (path, condition id) for the condition ids named directly by one dumped model."""
    if node.get("type") in CONDITION_REFERENCE_TYPES:
        yield f"{path}.condition".lstrip("."), node["condition"]
    if node.get("type") in CONDITION_LIST_REFERENCE_TYPES:
        for index, condition_id in enumerate(node["conditions"]):
            yield f"{path}.conditions.{index}".lstrip("."), condition_id
    for index, condition_id in enumerate(node.get("ends_when") or []):
        yield f"{path}.ends_when.{index}".lstrip("."), condition_id
    if "on" in node and node.get("condition") is not None:  # a TriggerDef
        yield f"{path}.condition".lstrip("."), node["condition"]


def _condition_references(node: object, path: str) -> Iterator[tuple[str, str]]:
    """Yield (path, condition id) for every condition id found in a dumped model."""
    if isinstance(node, dict):
        yield from _own_references(node, path)
        for key, value in node.items():
            child = f"{path}.{key}".lstrip(".")
            if key == "also_apply":
                for index, condition_id in enumerate(value):
                    yield f"{child}.{index}", condition_id
            else:
                yield from _condition_references(value, child)
    elif isinstance(node, list):
        for index, value in enumerate(node):
            yield from _condition_references(value, f"{path}.{index}".lstrip("."))


def _summon_paths(node: object, path: str) -> Iterator[str]:
    """Yield the path of every summon effect found in a dumped model."""
    if isinstance(node, dict):
        if node.get("type") == "summon":
            yield path
        for key, value in node.items():
            yield from _summon_paths(value, f"{path}.{key}".lstrip("."))
    elif isinstance(node, list):
        for index, value in enumerate(node):
            yield from _summon_paths(value, f"{path}.{index}".lstrip("."))


__all__ = ["ContentDB", "ContentError"]
