"""The hero creation step machine. Pure: it knows content and rules, never an LLM or a client."""

import re
from collections.abc import Callable, Collection
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from dnd.content import (
    STANDARD_ARRAY,
    Ability,
    CharacterDef,
    ClassDef,
    ContentDB,
    CreationDef,
    FeatureDef,
    PackageDef,
    Skill,
    SpellPicks,
    count_at,
    slot_row,
)
from dnd.content.schema.creatures import ABILITIES
from dnd.engine.heroes import Hero, HeroProfile

StepKind = Literal[
    "class",
    "abilities",
    "skills",
    "expertise",
    "equipment",
    "cantrips",
    "spells",
    "feature",
    "subclass",
    "profile",
    "review",
]
_FEATURE_PREFIX = "feature:"
_SLUG_LENGTH = 24


class IllegalAnswer(ValueError):  # noqa: N818
    """Raised when an answer does not fit the current step."""


class CampaignError(Exception):
    """A campaign refusal with a protocol `code`. It is not an `IllegalAnswer`: no answer was wrong."""

    def __init__(self, code: Literal["no_campaign", "party_full", "bad_campaign"], message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class StepOption(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str
    label: str
    description: str = ""


class Step(BaseModel):
    """What the player must answer now. `count` is how many picks; `values` is the score array for abilities."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    kind: StepKind
    options: tuple[StepOption, ...] = ()
    count: int = 1
    feature_id: str | None = None
    values: tuple[int, ...] = ()


class Answer(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    kind: StepKind
    picks: tuple[str, ...] = ()
    abilities: dict[Ability, int] | None = None
    profile: HeroProfile | None = None
    feature_id: str | None = None


class CreationDraft(BaseModel):
    """The answers so far. `trail` lists the answered step keys in order: the kind, or `feature:<id>`."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    level: int = Field(default=1, ge=1, le=20)
    class_id: str | None = None
    abilities: dict[Ability, int] | None = None
    skills: tuple[Skill, ...] = ()
    expertise: tuple[Skill, ...] = ()
    package_id: str | None = None
    cantrips: tuple[str, ...] = ()
    spells: tuple[str, ...] = ()
    feature_choices: dict[str, str] = Field(default_factory=dict)
    subclass_id: str | None = None
    profile: HeroProfile | None = None
    trail: tuple[str, ...] = ()


def _title(identifier: str) -> str:
    return identifier.replace("_", " ").title()


def _class_and_creation(content: ContentDB, draft: CreationDraft) -> tuple[ClassDef, CreationDef]:
    class_def = content.classes.get(draft.class_id or "")
    if class_def is None:
        msg = f"unknown class '{draft.class_id}'"
        raise IllegalAnswer(msg)
    if class_def.creation is None:
        msg = f"class '{class_def.id}' cannot be created"
        raise IllegalAnswer(msg)
    return class_def, class_def.creation


def _option_features(class_def: ClassDef, level: int) -> list[FeatureDef]:
    return [feature for feature in class_def.features if feature.options and feature.level <= level]


def _has_subclass_step(content: ContentDB, class_def: ClassDef, level: int) -> bool:
    has_subclasses = any(subclass.class_id == class_def.id for subclass in content.subclasses.values())
    return has_subclasses and level >= class_def.subclass_level


def _keys(content: ContentDB, draft: CreationDraft) -> list[str]:
    """The step keys of this draft, in order. Before a class is chosen only `class` is known."""
    if draft.class_id is None:
        return ["class"]
    class_def, creation = _class_and_creation(content, draft)
    keys = ["class", "abilities", "skills"]
    if creation.expertise > 0:
        keys.append("expertise")
    keys.append("equipment")
    if creation.spells is not None:
        keys.append("cantrips")
        if _highest_slot_level(class_def, draft.level) > 0:
            keys.append("spells")
    keys.extend(f"{_FEATURE_PREFIX}{feature.id}" for feature in _option_features(class_def, draft.level))
    if _has_subclass_step(content, class_def, draft.level):
        keys.append("subclass")
    keys.extend(["profile", "review"])
    return keys


def _highest_slot_level(class_def: ClassDef, level: int) -> int:
    slots = slot_row(class_def, level)
    return max((spell_level for spell_level, count in enumerate(slots, start=1) if count), default=0)


def current_step(content: ContentDB, draft: CreationDraft) -> Step:
    keys = _keys(content, draft)
    if "review" in draft.trail:
        raise IllegalAnswer("creation is complete")
    key = next(key for key in keys if key not in draft.trail)
    if key == "class":
        return _class_step(content)
    if key in ("profile", "review"):
        return Step(kind="profile" if key == "profile" else "review", count=0)
    class_def, creation = _class_and_creation(content, draft)
    if key.startswith(_FEATURE_PREFIX):
        return _feature_step(class_def, key.removeprefix(_FEATURE_PREFIX))
    builder = _STEP_BUILDERS[key]
    return builder(content, draft, class_def, creation)


def _class_step(content: ContentDB) -> Step:
    options = tuple(
        StepOption(id=class_def.id, label=class_def.name, description=f"d{class_def.hit_die} hit die")
        for class_def in sorted(content.classes.values(), key=lambda entry: entry.id)
        if class_def.creation is not None
    )
    return Step(kind="class", options=options)


def _abilities_step(_content: ContentDB, _draft: CreationDraft, _class_def: ClassDef, _creation: CreationDef) -> Step:
    options = tuple(StepOption(id=ability, label=ability.upper()) for ability in ABILITIES)
    return Step(kind="abilities", options=options, count=len(options), values=STANDARD_ARRAY)


def _skills_step(_content: ContentDB, _draft: CreationDraft, _class_def: ClassDef, creation: CreationDef) -> Step:
    options = tuple(StepOption(id=skill, label=_title(skill)) for skill in creation.skills.options)
    return Step(kind="skills", options=options, count=creation.skills.count)


def _expertise_step(_content: ContentDB, draft: CreationDraft, class_def: ClassDef, creation: CreationDef) -> Step:
    options = tuple(StepOption(id=skill, label=_title(skill)) for skill in [*class_def.skills, *draft.skills])
    return Step(kind="expertise", options=options, count=creation.expertise)


def _equipment_step(_content: ContentDB, _draft: CreationDraft, _class_def: ClassDef, creation: CreationDef) -> Step:
    options = tuple(
        StepOption(id=package.id, label=package.name, description=_package_text(package))
        for package in creation.packages
    )
    return Step(kind="equipment", options=options)


def _spell_step(
    kind: Literal["cantrips", "spells"],
    content: ContentDB,
    draft: CreationDraft,
    class_def: ClassDef,
    creation: CreationDef,
) -> Step:
    picks = _spell_picks(creation)
    counts = picks.cantrips if kind == "cantrips" else picks.known
    highest = _highest_slot_level(class_def, draft.level)
    options = []
    for spell_id in picks.options:
        spell = content.spells[spell_id]
        if (kind == "cantrips" and spell.level == 0) or (kind == "spells" and 1 <= spell.level <= highest):
            options.append(StepOption(id=spell_id, label=spell.name, description=spell.description))
    return Step(kind=kind, options=tuple(options), count=count_at(counts, draft.level))


def _cantrips_step(content: ContentDB, draft: CreationDraft, class_def: ClassDef, creation: CreationDef) -> Step:
    return _spell_step("cantrips", content, draft, class_def, creation)


def _spells_step(content: ContentDB, draft: CreationDraft, class_def: ClassDef, creation: CreationDef) -> Step:
    return _spell_step("spells", content, draft, class_def, creation)


def _subclass_step(content: ContentDB, _draft: CreationDraft, class_def: ClassDef, _creation: CreationDef) -> Step:
    options = tuple(
        StepOption(id=subclass.id, label=subclass.name)
        for subclass in content.subclasses.values()
        if subclass.class_id == class_def.id
    )
    return Step(kind="subclass", options=options)


def _feature_step(class_def: ClassDef, feature_id: str) -> Step:
    feature = next(feature for feature in class_def.features if feature.id == feature_id)
    options = tuple(
        StepOption(id=option.id, label=option.name, description=option.description) for option in feature.options
    )
    return Step(kind="feature", options=options, feature_id=feature_id)


_STEP_BUILDERS: dict[str, Callable[[ContentDB, CreationDraft, ClassDef, CreationDef], Step]] = {
    "abilities": _abilities_step,
    "skills": _skills_step,
    "expertise": _expertise_step,
    "equipment": _equipment_step,
    "cantrips": _cantrips_step,
    "spells": _spells_step,
    "subclass": _subclass_step,
}


def _spell_picks(creation: CreationDef) -> SpellPicks:
    if creation.spells is None:
        raise IllegalAnswer("this class has no spell picks")
    return creation.spells


def _package_text(package: PackageDef) -> str:
    parts = [package.armor, package.shield, *package.weapons]
    return ", ".join(_title(part) for part in parts if part)


def _step_key(step: Step) -> str:
    return f"{_FEATURE_PREFIX}{step.feature_id}" if step.kind == "feature" else step.kind


def _check_picks(step: Step, picks: tuple[str, ...]) -> None:
    allowed = {option.id for option in step.options}
    if len(picks) != step.count:
        msg = f"step '{step.kind}' needs {step.count} picks, got {len(picks)}"
        raise IllegalAnswer(msg)
    if len(set(picks)) != len(picks):
        msg = f"step '{step.kind}': a pick appears twice"
        raise IllegalAnswer(msg)
    for pick in picks:
        if pick not in allowed:
            msg = f"step '{step.kind}': '{pick}' is not an option"
            raise IllegalAnswer(msg)


def answer(content: ContentDB, draft: CreationDraft, reply: Answer) -> CreationDraft:
    """Return the draft with one more answer. A class answer is allowed at any time and resets later answers."""
    if reply.kind == "class":
        return _answer_class(content, draft, reply)
    step = current_step(content, draft)
    if reply.kind != step.kind or reply.feature_id != step.feature_id:
        msg = f"expected an answer for step '{step.kind}', got '{reply.kind}'"
        raise IllegalAnswer(msg)
    update: dict[str, object] = {"trail": (*draft.trail, _step_key(step))}
    if step.kind == "abilities":
        update["abilities"] = _checked_abilities(reply)
    elif step.kind == "profile":
        update["profile"] = _checked_profile(reply)
    elif step.kind != "review":
        _check_picks(step, reply.picks)
        update.update(_pick_update(step, reply.picks, draft))
    return draft.model_copy(update=update)


def _answer_class(content: ContentDB, draft: CreationDraft, reply: Answer) -> CreationDraft:
    step = Step(kind="class", options=current_step(content, CreationDraft(level=draft.level)).options)
    _check_picks(step, reply.picks)
    if draft.class_id == reply.picks[0]:
        return draft
    return CreationDraft(level=draft.level, class_id=reply.picks[0], trail=("class",))


def _checked_abilities(reply: Answer) -> dict[Ability, int]:
    abilities = reply.abilities
    if abilities is None or set(abilities) != set(ABILITIES) or sorted(abilities.values()) != sorted(STANDARD_ARRAY):
        msg = f"abilities must use each of {list(STANDARD_ARRAY)} once"
        raise IllegalAnswer(msg)
    return dict(abilities)


def _checked_profile(reply: Answer) -> HeroProfile:
    if reply.profile is None or not reply.profile.name.strip():
        raise IllegalAnswer("a hero needs a name")
    return reply.profile.model_copy(update={"name": reply.profile.name.strip()})


_PICK_KINDS = ("skills", "expertise", "cantrips", "spells")


def _pick_update(step: Step, picks: tuple[str, ...], draft: CreationDraft) -> dict[str, object]:
    if step.kind in _PICK_KINDS:
        return {step.kind: picks}
    if step.kind == "equipment":
        return {"package_id": picks[0]}
    if step.kind == "subclass":
        return {"subclass_id": picks[0]}
    return {"feature_choices": {**draft.feature_choices, step.feature_id or "": picks[0]}}


def back(draft: CreationDraft) -> CreationDraft:
    """Clear the last answer. On an empty trail the draft is unchanged."""
    if not draft.trail:
        return draft
    key = draft.trail[-1]
    trail = draft.trail[:-1]
    if key == "class":
        return CreationDraft(level=draft.level)
    update: dict[str, object] = {"trail": trail}
    if key.startswith(_FEATURE_PREFIX):
        feature_id = key.removeprefix(_FEATURE_PREFIX)
        update["feature_choices"] = {name: value for name, value in draft.feature_choices.items() if name != feature_id}
    elif key == "equipment":
        update["package_id"] = None
    elif key in ("abilities", "profile", "subclass"):
        update["subclass_id" if key == "subclass" else key] = None
    elif key in ("skills", "expertise", "cantrips", "spells"):
        update[key] = ()
    return draft.model_copy(update=update)


def recommended_answers(content: ContentDB, class_id: str) -> dict[Ability, int]:
    """The class's recommended ability assignment."""
    creation = content.classes[class_id].creation
    if creation is None:
        msg = f"class '{class_id}' cannot be created"
        raise IllegalAnswer(msg)
    return dict(creation.recommended_abilities)


def _slug(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")[:_SLUG_LENGTH].strip("_")
    return slug or "hero"


def _hero_id(name: str, taken_ids: Collection[str]) -> str:
    base = f"hero_{_slug(name)}"
    hero_id = base
    number = 2
    while hero_id in taken_ids:
        hero_id = f"{base}_{number}"
        number += 1
    return hero_id


def _count_problems(content: ContentDB, draft: CreationDraft) -> list[str]:
    """Check each pick count against the step that asked for it."""
    problems = []
    keys = _keys(content, draft)
    class_def, creation = _class_and_creation(content, draft)
    for kind, picks in (
        ("skills", draft.skills),
        ("expertise", draft.expertise),
        ("cantrips", draft.cantrips),
        ("spells", draft.spells),
    ):
        if kind in keys:
            count = _STEP_BUILDERS[kind](content, draft, class_def, creation).count
            if len(picks) != count:
                problems.append(f"{kind}: {len(picks)} picked, {count} needed")
    return problems


def finish(content: ContentDB, draft: CreationDraft, taken_ids: Collection[str] = ()) -> Hero:
    """Build the hero of a complete draft. `taken_ids` are the hero ids already in the campaign."""
    if "review" not in draft.trail or draft.profile is None or draft.abilities is None:
        raise IllegalAnswer("creation is not complete")
    class_def, creation = _class_and_creation(content, draft)
    package = next((package for package in creation.packages if package.id == draft.package_id), None)
    if package is None:
        msg = f"unknown equipment package '{draft.package_id}'"
        raise IllegalAnswer(msg)
    definition = CharacterDef(
        id=_hero_id(draft.profile.name, taken_ids),
        name=draft.profile.name,
        class_id=class_def.id,
        subclass_id=draft.subclass_id,
        level=draft.level,
        abilities=draft.abilities,
        armor=package.armor,
        shield=package.shield,
        weapons=list(package.weapons),
        items=dict(package.items),
        choices=dict(draft.feature_choices),
        spells=[*draft.cantrips, *draft.spells],
        skills=list(draft.skills),
        expertise=list(draft.expertise),
    )
    problems = [*_count_problems(content, draft), *content.character_problems(definition)]
    if problems:
        msg = "the hero is not legal: " + "; ".join(problems)
        raise IllegalAnswer(msg)
    return Hero.fresh(definition, draft.profile)
