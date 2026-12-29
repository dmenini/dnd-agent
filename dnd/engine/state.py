"""The complete, serializable state of a game."""

from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from dnd.content import (
    Ability,
    ActionDef,
    ArmorDef,
    AttackDef,
    BonusSimpleType,
    Boundary,
    Cell,
    ConditionDef,
    ConsumableDef,
    CreatureType,
    DamageType,
    Mark,
    MonsterDef,
    Rule,
    Skill,
    SpellDef,
    SummonControl,
    TriggerDef,
    WeaponDef,
)
from dnd.engine.choices import Choice, PendingChoice
from dnd.engine.dice import Dice
from dnd.engine.events import EncounterResult, check_winner
from dnd.engine.geometry import GridMap
from dnd.engine.heroes import Hero


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ConditionEndPoint(BaseModel):
    """When an instance ends: at the `at` boundary of the turn of creature `of`, in round `round`."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    of: str
    at: Boundary
    round: int

    def __deepcopy__(self, memo: dict[int, object] | None = None) -> Self:
        return self


class ActiveRepeatSave(BaseModel):
    """A save the bearer repeats at the `at` boundary of its own turn. `dc` is the DC when the caster applied it."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    ability: Ability
    at: Boundary
    dc: int

    def __deepcopy__(self, memo: dict[int, object] | None = None) -> Self:
        return self


class ActiveCondition(BaseModel):
    """A condition on a creature. Frozen: a change is a replacement in the creature's list."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    condition: str
    source: str
    caster: str | None = None
    end: ConditionEndPoint | None = None
    concentration: bool = False
    repeat_save: ActiveRepeatSave | None = None
    stealth_dc: int | None = None

    def __deepcopy__(self, memo: dict[int, object] | None = None) -> Self:
        return self


class Concentration(BaseModel):
    """The spell a creature concentrates on. Frozen: a change is a replacement of the creature's field.

    `ends_round` is informational; the linked condition instances carry the real end points.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    spell: str
    ends_round: int | None = None

    def __deepcopy__(self, memo: dict[int, object] | None = None) -> Self:
        return self


class TurnBudget(_Model):
    actions: int = 1
    bonus_actions: int = 1
    reaction_available: bool = True
    movement_left_ft: int = 0
    disengaged: bool = False
    cast_bonus_action_spell: bool = False
    cast_leveled_action_spell: bool = False
    attacks_made: int = 0
    attacks_left: int = 0  # swings left from an Attack action already spent (Multiattack)
    summon_commanded: bool = False  # the owner has spent its bonus action on commanding a summon this turn

    @property
    def can_attack(self) -> bool:
        return self.actions >= 1 or self.attacks_left > 0


class DeathSaves(_Model):
    successes: int = 0
    failures: int = 0
    stable: bool = False


class SourcedRule(_Model):
    source: str
    rule: Rule


class SourcedTrigger(_Model):
    source: str
    trigger: TriggerDef


class SummonInfo(_Model):
    owner: str
    control: SummonControl
    targetable: bool
    sees: bool
    blocks: bool


class Creature(_Model):
    id: str
    name: str
    party: str
    kind: Literal["character", "monster"]
    creature_type: CreatureType
    ref: str
    level: int
    abilities: dict[Ability, int]
    proficiency_bonus: int
    saves: list[Ability]
    skills: list[Skill] = Field(default_factory=list)
    expertise: list[Skill] = Field(default_factory=list)
    max_hp: int
    hp: int
    speed_ft: int
    position: Cell
    base_ac: int | None
    armor: ArmorDef | None
    shield: ArmorDef | None
    weapons: list[WeaponDef]
    weapon_proficiencies: list[str]
    armor_proficiencies: list[str]
    attacks: list[AttackDef]
    attacks_per_action: int = 1
    rules: list[SourcedRule]
    triggers: list[SourcedTrigger]
    actions: list[ActionDef]
    resources: dict[str, int]
    max_resources: dict[str, int] = Field(default_factory=dict)
    items: dict[str, int]
    spells: list[SpellDef] = Field(default_factory=list)
    spell_ability: Ability | None = None
    resistances: list[DamageType]
    immunities: list[DamageType]
    vulnerabilities: list[DamageType]
    conditions: list[ActiveCondition] = Field(default_factory=list)
    concentration: Concentration | None = None
    budget: TurnBudget = Field(default_factory=TurnBudget)
    death_saves: DeathSaves = Field(default_factory=DeathSaves)
    dead: bool = False
    marks: list[Mark] = Field(default_factory=list)
    bonus_simple_actions: list[BonusSimpleType] = Field(default_factory=list)
    summon: SummonInfo | None = None
    gone: bool = False

    def add_mark(self, mark: Mark) -> None:
        if mark not in self.marks:
            self.marks.append(mark)

    @property
    def is_conscious(self) -> bool:
        return not self.dead and self.hp > 0

    @property
    def is_alive(self) -> bool:
        return not self.dead


class MoveInProgress(_Model):
    actor: str
    remaining: list[Cell]
    cost_per_step: list[int]
    offered: list[str] = Field(default_factory=list)  # creatures already offered a reaction for the next step


class CastInProgress(_Model):
    """An area or cell spell waiting for its aim: nothing is spent yet."""

    actor: str
    spell: str
    slot: int | None


class Sighting(_Model):
    """Where and when a party last knew where an enemy was."""

    creature: str
    cell: Cell
    round: int


class Outcome(_Model):
    result: EncounterResult = "victory"
    winner: str | None
    round: int

    @model_validator(mode="after")
    def _winner_matches_result(self) -> Self:
        check_winner(self.result, self.winner)
        return self


class GameState(_Model):
    encounter: str
    content_version: str
    seed: int
    dice: Dice
    grid: GridMap
    round: int
    turn_order: list[str]
    turn_index: int
    creatures: dict[str, Creature]
    parties: dict[str, str]
    conditions: dict[str, ConditionDef]
    consumables: dict[str, ConsumableDef]
    pending: PendingChoice | None
    move_in_progress: MoveInProgress | None = None
    cast_in_progress: CastInProgress | None = None
    outcome: Outcome | None = None
    sightings: dict[str, list[Sighting]] = Field(default_factory=dict)  # party id -> sightings by creature id
    disengage_after_rounds: int = 3  # end as disengaged after this many full rounds without contact
    last_contact_round: int = 0  # last round in which any party knew where a conscious enemy was
    summon_defs: dict[str, MonsterDef] = Field(default_factory=dict)
    summon_counter: int = 0
    history: list[Choice] = Field(default_factory=list)
    heroes: list[Hero] | None = None  # the campaign heroes that started the fight, kept for saves
    hero_party: str | None = None

    @property
    def current_actor(self) -> Creature:
        return self.creatures[self.turn_order[self.turn_index]]
