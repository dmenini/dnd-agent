"""Build a new game from content."""

from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from typing import Literal

from dnd.content import (
    BonusSimpleType,
    Cell,
    CharacterDef,
    ContentDB,
    EncounterDef,
    FeatureDef,
    MemberDef,
    MonsterDef,
    ResourceDef,
)
from dnd.content.schema.effects import summon_effects
from dnd.engine.abilities import ability_mod, proficiency_bonus, spell_bonuses
from dnd.engine.dice import Dice
from dnd.engine.events import Event, InitiativeEntry, InitiativeRolled
from dnd.engine.expressions import evaluate
from dnd.engine.geometry import GridMap
from dnd.engine.heroes import Hero
from dnd.engine.monsters import build_monster
from dnd.engine.state import ActiveCondition, Creature, GameState, SourcedRule, SourcedTrigger
from dnd.engine.turns import start_turn


def new_game(
    content: ContentDB,
    encounter: EncounterDef | str,
    seed: int,
    *,
    forced_rolls: Sequence[int] = (),
    heroes: Sequence[Hero] | None = None,
    hero_party: str | None = None,
) -> tuple[GameState, list[Event]]:
    encounter_def = content.encounters[encounter] if isinstance(encounter, str) else encounter
    check_heroes(content, encounter_def, heroes, hero_party)
    if heroes is not None:
        encounter_def = _with_heroes(encounter_def, heroes, hero_party)
    dice = Dice(seed=seed, forced=list(forced_rolls))
    monster_names = [
        content.monsters[member.ref].name
        for party in encounter_def.parties
        for member in party.members
        if member.kind == "monster"
    ]
    name_counts = Counter(monster_names)
    next_number: dict[str, int] = {}
    hero_by_id = {hero.definition.id: hero for hero in heroes or ()}
    creatures: dict[str, Creature] = {}
    for party in encounter_def.parties:
        for member in party.members:
            creature = _build_creature(content, member, party.id, hero_by_id.get(member.id))
            if creature.kind == "monster" and name_counts[creature.name] > 1:
                next_number[creature.name] = next_number.get(creature.name, 0) + 1
                creature = creature.model_copy(update={"name": f"{creature.name} {next_number[creature.name]}"})
            creatures[member.id] = creature

    entries = []
    for member_order, creature in enumerate(creatures.values()):
        roll = dice.d20("normal").kept
        total = roll + ability_mod(creature.abilities["dex"])
        entries.append((total, creature.abilities["dex"], member_order, creature.id, roll))
    entries.sort(key=lambda entry: (-entry[0], -entry[1], entry[2]))

    built = GameState(
        encounter=encounter_def.id,
        content_version=content.version,
        seed=seed,
        dice=dice,
        grid=GridMap.from_rows(content.maps[encounter_def.map].rows),
        round=1,
        turn_order=[entry[3] for entry in entries],
        turn_index=0,
        creatures=creatures,
        parties={party.id: party.name for party in encounter_def.parties},
        conditions=dict(content.conditions),
        consumables=dict(content.consumables),
        pending=None,
        disengage_after_rounds=encounter_def.disengage_after_rounds,
        summon_defs=_summon_defs(content, creatures.values()),
        heroes=None if heroes is None else list(heroes),
        hero_party=hero_party if heroes is not None else None,
    )
    # Rebuild from plain data once per game: deep copies share content defs, so this keeps a game from sharing them
    # with the content.
    state = GameState.model_validate(built.model_dump())
    events: list[Event] = [
        InitiativeRolled(order=[InitiativeEntry(actor=entry[3], roll=entry[4], total=entry[0]) for entry in entries])
    ]
    start_turn(state, events)
    return state, events


def _summon_defs(content: ContentDB, creatures: Iterable[Creature]) -> dict[str, MonsterDef]:
    """Copy the stat block of every monster that a creature's spells can summon."""
    spells = [spell for creature in creatures for spell in creature.spells]
    monster_ids = {summon.monster for spell in spells for summon in summon_effects(spell.effects)}
    return {monster_id: content.monsters[monster_id] for monster_id in sorted(monster_ids)}


def check_heroes(
    content: ContentDB, encounter: EncounterDef, heroes: Sequence[Hero] | None, hero_party: str | None
) -> None:
    """Raise ValueError when the heroes cannot start the encounter in `hero_party`. `new_game` runs this first."""
    if heroes is None:
        if hero_party is not None:
            msg = "hero_party needs heroes"
            raise ValueError(msg)
        return
    if hero_party is None:
        msg = "hero_party is required with heroes"
        raise ValueError(msg)
    if hero_party not in [party.id for party in encounter.parties]:
        msg = f"unknown hero_party '{hero_party}'"
        raise ValueError(msg)
    other_ids = {member.id for party in encounter.parties if party.id != hero_party for member in party.members}
    start_cells = [member.at for party in encounter.parties if party.id == hero_party for member in party.members]
    if len(heroes) > len(start_cells):
        msg = f"more heroes than start cells ({len(heroes)} > {len(start_cells)})"
        raise ValueError(msg)
    if not heroes:
        msg = "no heroes"
        raise ValueError(msg)
    _check_hero_models(content, heroes, other_ids)
    for hero, at in zip(heroes, start_cells, strict=False):
        if build_hero(content, hero, hero_party, at).hp <= 0:
            msg = f"hero is at 0 HP: '{hero.definition.id}'"
            raise ValueError(msg)


def _check_hero_models(content: ContentDB, heroes: Sequence[Hero], other_ids: set[str]) -> None:
    problems: list[str] = []
    seen_ids: set[str] = set()
    for hero in heroes:
        hero_id = hero.definition.id
        if hero_id in seen_ids:
            msg = f"duplicate hero id '{hero_id}'"
            raise ValueError(msg)
        seen_ids.add(hero_id)
        if hero_id in other_ids:
            msg = f"hero id clashes with a member id: '{hero_id}'"
            raise ValueError(msg)
        problems.extend(content.character_problems(hero.definition))
        problems.extend(_item_problems(content, hero))
    if problems:
        msg = "invalid hero: " + "; ".join(problems)
        raise ValueError(msg)


def _with_heroes(encounter: EncounterDef, heroes: Sequence[Hero], hero_party: str | None) -> EncounterDef:
    """Return the encounter with the members of `hero_party` replaced by the heroes, on the original start cells."""
    start_cells = [member.at for party in encounter.parties if party.id == hero_party for member in party.members]
    members = [
        MemberDef(id=hero.definition.id, kind="character", ref=hero.definition.id, at=at)
        for hero, at in zip(heroes, start_cells, strict=False)
    ]
    parties = [
        party.model_copy(update={"members": members}) if party.id == hero_party else party
        for party in encounter.parties
    ]
    return encounter.model_copy(update={"parties": parties})


def _item_problems(content: ContentDB, hero: Hero) -> list[str]:
    prefix = f"hero {hero.definition.id}: items"
    return [f"{prefix}: unknown consumable '{item_id}'" for item_id in hero.items if item_id not in content.consumables]


def _build_creature(content: ContentDB, member: MemberDef, party_id: str, hero: Hero | None = None) -> Creature:
    if member.kind == "character":
        if hero is not None:
            return build_hero(content, hero, party_id, member.at)
        return build_character(content, content.characters[member.ref], member.id, party_id, member.at)
    return build_monster(content.monsters[member.ref], member, party_id)


def _selected_features(features: list[FeatureDef], level: int, choices: dict[str, str]) -> list[tuple[str, FeatureDef]]:
    """Return (source id, feature) pairs; a feature with options also yields its chosen option.

    A selected feature drops the feature it `replaces`.
    """
    selected: list[tuple[str, FeatureDef]] = []
    for feature in features:
        if feature.level > level:
            continue
        selected.append((feature.id, feature))
        if feature.options:
            chosen = choices.get(feature.id)
            selected.extend((option.id, option) for option in feature.options if option.id == chosen)
    replaced = {feature.replaces for _, feature in selected if feature.replaces is not None}
    return [(source, feature) for source, feature in selected if feature.id not in replaced]


def _character_features(content: ContentDB, definition: CharacterDef) -> list[tuple[str, FeatureDef]]:
    features = list(content.classes[definition.class_id].features)
    if definition.subclass_id is not None:
        features.extend(content.subclasses[definition.subclass_id].features)
    return _selected_features(features, definition.level, definition.choices)


def resource_recharge(content: ContentDB, definition: CharacterDef) -> dict[str, Literal["short_rest", "long_rest"]]:
    """Map each resource id of the character to when it refills. A built creature does not keep this."""
    recharge: dict[str, Literal["short_rest", "long_rest"]] = {
        resource.id: resource.recharge
        for _, feature in _character_features(content, definition)
        for resource in feature.resources
    }
    spellcasting = content.classes[definition.class_id].spellcasting
    if spellcasting is not None:
        slots = spellcasting.slots.get(definition.level, [])
        recharge.update({f"spell_slot_{level}": "long_rest" for level, count in enumerate(slots, start=1) if count})
    return recharge


def build_hero(content: ContentDB, hero: Hero, party_id: str, at: Cell) -> Creature:
    """Build a creature from a campaign hero: a fresh character with the hero's status applied."""
    definition = hero.definition
    creature = build_character(content, definition, definition.id, party_id, at, items=hero.items)
    resources = dict(creature.max_resources)
    for resource_id, amount in hero.spent.items():
        if resource_id in resources:
            resources[resource_id] = max(0, resources[resource_id] - amount)
    conditions = [
        ActiveCondition(condition="exhaustion", source=f"campaign_{level}") for level in range(1, hero.exhaustion + 1)
    ]
    hp = max(0, creature.max_hp - hero.damage_taken)
    return creature.model_copy(
        update={"hp": hp, "resources": resources, "items": dict(hero.items), "conditions": conditions}
    )


def build_character(
    content: ContentDB,
    definition: CharacterDef,
    creature_id: str,
    party_id: str,
    at: Cell,
    *,
    items: Mapping[str, int] | None = None,
) -> Creature:
    """Build a fresh character: full HP, full resources. The item actions come from `items`, else the definition."""
    inventory = dict(definition.items if items is None else items)
    class_def = content.classes[definition.class_id]
    selected = _character_features(content, definition)

    bonus = proficiency_bonus(definition.level)
    spellcasting = class_def.spellcasting
    casting_mod = None if spellcasting is None else ability_mod(definition.abilities[spellcasting.ability])
    spell_attack, spell_dc = spell_bonuses(bonus, casting_mod)
    variables = {
        "level": definition.level,
        "proficiency_bonus": bonus,
        "spell_attack": spell_attack,
        "spell_dc": spell_dc,
        "spell_level": 0,
        "damage": 0,
    }
    variables.update({f"{ability}_mod": ability_mod(score) for ability, score in definition.abilities.items()})
    con_mod = variables["con_mod"]
    max_hp = class_def.hit_die + con_mod + (definition.level - 1) * (class_def.hit_die // 2 + 1 + con_mod)

    rules = [SourcedRule(source=source, rule=rule) for source, feature in selected for rule in feature.rules]
    triggers = [
        SourcedTrigger(source=source, trigger=trigger) for source, feature in selected for trigger in feature.triggers
    ]
    actions = [action for _, feature in selected for action in feature.actions]
    bonus_simple_actions: list[BonusSimpleType] = list(
        dict.fromkeys(action for _, feature in selected for action in feature.bonus_actions)
    )
    resource_defs: list[ResourceDef] = [resource for _, feature in selected for resource in feature.resources]
    actions.extend(
        content.consumables[item_id].use.model_copy(update={"id": item_id})
        for item_id, count in inventory.items()
        if count > 0
    )
    resources = {resource.id: evaluate(resource.max, variables).total for resource in resource_defs}
    if spellcasting is not None:
        slots = spellcasting.slots.get(definition.level, [])
        resources.update({f"spell_slot_{level}": count for level, count in enumerate(slots, start=1) if count})
    return Creature(
        id=creature_id,
        name=definition.name,
        party=party_id,
        kind="character",
        creature_type="humanoid",
        ref=definition.id,
        level=definition.level,
        abilities=definition.abilities,
        proficiency_bonus=bonus,
        saves=list(class_def.saves),
        skills=list(dict.fromkeys([*class_def.skills, *definition.skills])),
        expertise=list(definition.expertise),
        max_hp=max_hp,
        hp=max_hp,
        speed_ft=definition.speed_ft,
        position=at,
        base_ac=None,
        armor=content.armor[definition.armor] if definition.armor else None,
        shield=content.armor[definition.shield] if definition.shield else None,
        weapons=[content.weapons[weapon_id] for weapon_id in definition.weapons],
        weapon_proficiencies=list(class_def.weapon_proficiencies),
        armor_proficiencies=list(class_def.armor_proficiencies),
        attacks=[],
        rules=rules,
        triggers=triggers,
        actions=actions,
        resources=resources,
        max_resources=dict(resources),
        items=inventory,
        spells=[content.spells[spell_id] for spell_id in definition.spells],
        spell_ability=None if spellcasting is None else spellcasting.ability,
        resistances=[],
        immunities=[],
        vulnerabilities=[],
        bonus_simple_actions=bonus_simple_actions,
    )
