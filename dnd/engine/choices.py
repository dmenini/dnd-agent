"""Options offered to players and the choices they submit."""

from collections.abc import Sequence
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from dnd.content import ActionCost, AreaShape, Cell, CreatureType, SpellTargetKind, TargetSide

MAX_WAYPOINTS = 10
MAX_SUMMON_PATH = 24  # cells; enough for 120 ft of single steps

SimpleType = Literal["dash", "disengage", "dodge", "hide", "stand_up", "end_turn", "decline", "cancel"]
OptionCost = Literal[ActionCost, "movement"]
SpellEffectKind = Literal["damage", "heal", "buff", "control", "cure", "summon", "other"]  # what a spell does


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class AttackMode(_Model):
    attack: str
    target: str
    mode: Literal["advantage", "disadvantage"]


class CellTactics(_Model):
    provokes: list[str] = Field(default_factory=list)
    attack_modes: list[AttackMode] = Field(default_factory=list)


class MoveOption(_Model):
    type: Literal["move"] = "move"
    label: str
    cost: OptionCost = "movement"
    reachable: dict[str, int]
    tactics: dict[str, CellTactics] = Field(default_factory=dict)  # "x,y" key; only cells with non-empty tactics


class AttackOption(_Model):
    type: Literal["attack"] = "attack"
    label: str
    cost: OptionCost = "action"
    attack: str
    targets: list[str]
    modes: dict[str, Literal["advantage", "disadvantage"]] = Field(default_factory=dict)
    reckless: bool = False


class UseOption(_Model):
    type: Literal["use"] = "use"
    label: str
    cost: OptionCost
    action: str
    targets: list[str]


class CastOption(_Model):
    type: Literal["cast"] = "cast"
    label: str
    cost: OptionCost
    spell: str
    level: int
    slots: list[int] = Field(default_factory=list)  # castable slot levels; empty for cantrips
    target: SpellTargetKind
    targets: list[str] = Field(default_factory=list)
    count: dict[int, int] = Field(default_factory=dict)  # slot level (0 for cantrips) -> targets to pick
    distinct: bool = False  # count is a maximum and each target can be picked once
    shape: AreaShape | None = None
    size_ft: int | None = None
    range_ft: int
    cures: dict[str, list[str]] = Field(default_factory=dict)  # target id -> condition ids the spell can remove
    creature_types: list[CreatureType] = Field(default_factory=list)  # allowed creature types; empty means any
    side: TargetSide | None = None  # which creatures a creature or creatures spell can target; None for other spells
    cure_conditions: list[str] = Field(default_factory=list)  # every condition the spell can remove
    effect: SpellEffectKind = "other"
    name: str = ""
    school: str = ""
    description: str = ""
    damage: str | None = None  # for example "3d6 fire"; None when the spell does no damage
    heal: str | None = None  # for example "1d8 + 3" (modifiers filled in); None if no heal


class AimOption(_Model):
    """Where an area or cell spell can be aimed. Lists cells only, never the creatures in them."""

    type: Literal["aim"] = "aim"
    label: str
    name: str
    cost: OptionCost
    spell: str
    slot: int | None
    template: list[Cell] = Field(default_factory=list)  # offsets from the aim cell, shared by all `aims`
    aims: dict[str, list[int]] = Field(default_factory=dict)  # "x,y" aim cell -> template indexes not hit
    cells: dict[str, list[Cell]] = Field(default_factory=dict)  # "x,y" aim cell -> hit cells (cones, cubes, lines)
    sculpt_max: int = 0  # creatures the caster may protect from the spell


class SimpleOption(_Model):
    type: SimpleType
    label: str
    cost: OptionCost


class OpportunityAttackOption(_Model):
    type: Literal["opportunity_attack"] = "opportunity_attack"
    label: str
    cost: OptionCost = "reaction"
    attack: str
    target: str


class SummonMoveOption(_Model):
    """Move a commanded summon with its own movement. The first command of a turn costs the owner's bonus action."""

    type: Literal["summon_move"] = "summon_move"
    label: str
    summon: str
    cost: OptionCost = "bonus_action"  # "free" once the owner has commanded a summon this turn
    cells: list[Cell]  # cells the summon can end its move on


class SummonAttackOption(_Model):
    """Attack with a commanded summon, one option per attack of the summon, as `AttackOption`."""

    type: Literal["summon_attack"] = "summon_attack"
    label: str
    summon: str
    cost: OptionCost = "bonus_action"  # "free" once the owner has commanded a summon this turn
    attack: str
    targets: list[str]
    modes: dict[str, Literal["advantage", "disadvantage"]] = Field(default_factory=dict)


Option = Annotated[
    MoveOption
    | AttackOption
    | UseOption
    | CastOption
    | AimOption
    | SimpleOption
    | OpportunityAttackOption
    | SummonMoveOption
    | SummonAttackOption,
    Field(discriminator="type"),
]


class MoveChoice(_Model):
    type: Literal["move"] = "move"
    to: Cell
    via: list[Cell] = Field(default_factory=list, max_length=MAX_WAYPOINTS)


class AttackChoice(_Model):
    type: Literal["attack"] = "attack"
    attack: str
    target: str
    bonus: bool = False
    reckless: bool = False


class UseChoice(_Model):
    type: Literal["use"] = "use"
    action: str
    target: str


class CastChoice(_Model):
    type: Literal["cast"] = "cast"
    spell: str
    slot: int | None = None
    targets: list[str] = Field(default_factory=list)
    condition: str | None = None  # the condition a cure removes, when the target has several


class AimChoice(_Model):
    type: Literal["aim"] = "aim"
    at: Cell
    sculpt: list[str] = Field(default_factory=list)  # creatures protected by Sculpt Spells


class SimpleChoice(_Model):
    type: SimpleType
    bonus: bool = False


def simple_choice_for(option: SimpleOption) -> SimpleChoice:
    """The choice that takes `option`: a bonus-action option gives a bonus-action choice."""
    return SimpleChoice(type=option.type, bonus=option.cost == "bonus_action")


def pick_simple_option(
    options: Sequence[SimpleOption], simple_type: SimpleType, *, bonus: bool | None
) -> SimpleOption | None:
    """The offered option of `simple_type`. `bonus` picks that cost. `None` prefers the action version."""
    offered = [option for option in options if option.type == simple_type]
    if bonus is not None:
        return next((option for option in offered if (option.cost == "bonus_action") == bonus), None)
    return next((option for option in offered if option.cost != "bonus_action"), offered[0] if offered else None)


class OpportunityAttackChoice(_Model):
    type: Literal["opportunity_attack"] = "opportunity_attack"
    attack: str
    target: str


class SummonMoveChoice(_Model):
    type: Literal["summon_move"] = "summon_move"
    summon: str
    path: list[Cell] = Field(min_length=1, max_length=MAX_SUMMON_PATH)  # waypoints; the last cell is the destination


class SummonAttackChoice(_Model):
    type: Literal["summon_attack"] = "summon_attack"
    summon: str
    target: str
    attack: str


Choice = Annotated[
    MoveChoice
    | AttackChoice
    | UseChoice
    | CastChoice
    | AimChoice
    | SimpleChoice
    | OpportunityAttackChoice
    | SummonMoveChoice
    | SummonAttackChoice,
    Field(discriminator="type"),
]


class PendingChoice(_Model):
    actor: str
    kind: Literal["turn", "reaction", "aim"]
    options: list[Option]


class IllegalChoice(ValueError):  # noqa: N818
    """Raised when a submitted choice is not among the pending options."""
