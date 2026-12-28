from collections.abc import Callable, Sequence

import pytest

from dnd.content import ConditionDef, ContentDB, DamageType, FeatureDef, Hook, MonsterDef, TriggerDef
from dnd.content.schema.effects import DamageEffect
from dnd.content.schema.rules import Rule
from dnd.engine import apply, new_game
from dnd.engine.choices import AimChoice, AttackChoice, CastChoice, MoveChoice, OpportunityAttackChoice, SimpleChoice
from dnd.engine.combat import resolve_attack
from dnd.engine.durations import remove_conditions
from dnd.engine.events import (
    ConditionAdded,
    ConditionRemoved,
    DamageDealt,
    DeathSaveRolled,
    Event,
    Healed,
    SavingThrowRolled,
    TurnEnded,
)
from dnd.engine.profiles import attack_profiles
from dnd.engine.state import ActiveCondition, ConditionEndPoint, GameState, SourcedTrigger
from dnd.engine.triggers import HookContext, fire

Arena = Callable[..., tuple[GameState, list[Event]]]

ROWS = ["########", "#......#", "########"]
MEMBERS = [
    ("a", "aria", "character", "aria", (1, 1)),
    ("b", "wolf", "monster", "wolf", (6, 1)),
]
ARIA_FIRST = [20, 1]
HURT_HP = 5

REGENERATION = TriggerDef.model_validate({"on": "turn_start", "effects": [{"type": "heal", "amount": 3}]})
BLESSED_REGENERATION = TriggerDef.model_validate(
    {
        "on": "turn_start",
        "when": {"type": "self_has_condition", "condition": "blessed"},
        "effects": [{"type": "heal", "amount": 3}],
    }
)
RELIEF_AFTER_BLESS = TriggerDef.model_validate(
    {"on": "condition_ended", "condition": "blessed", "effects": [{"type": "heal", "amount": 2}]}
)
LIFE_STEAL = TriggerDef.model_validate({"on": "dealt_damage", "effects": [{"type": "heal", "amount": "damage // 2"}]})
BURNING = ConditionDef(
    id="burning",
    name="Burning",
    description="Takes 5 fire damage at the start of each of its turns",
    triggers=[
        TriggerDef.model_validate(
            {"on": "turn_start", "effects": [{"type": "damage", "amount": 5, "damage_type": "fire"}]}
        )
    ],
)
GLOWING = ConditionDef(
    id="glowing",
    name="Glowing",
    description="Heals 2 at the end of each of its turns",
    triggers=[TriggerDef.model_validate({"on": "turn_end", "effects": [{"type": "heal", "amount": 2}]})],
)


@pytest.fixture
def game(arena_content: Callable[..., ContentDB]) -> Callable[..., GameState]:
    """A game where Aria acts first, then a wolf with `wolf_triggers` on a test trait, with `conditions` added."""

    def build(wolf_triggers: Sequence[TriggerDef] = (), conditions: Sequence[ConditionDef] = ()) -> GameState:
        content = arena_content(ROWS, MEMBERS)
        trait = FeatureDef(id="test_trait", name="Test trait", description="Test", triggers=list(wolf_triggers))
        wolf = content.monsters["wolf"].model_copy(update={"traits": [trait]})
        extended = content.extend(
            monsters={"wolf": wolf}, conditions={condition.id: condition for condition in conditions}
        )
        state, _ = new_game(extended, "arena", 1, forced_rolls=ARIA_FIRST)
        assert state.turn_order == ["aria", "wolf"]
        return state

    return build


Game = Callable[..., GameState]


def _healed(events: list[Event], target: str) -> list[Healed]:
    return [event for event in events if isinstance(event, Healed) and event.target == target]


def test_turn_start_trigger_heals_the_owner(game: Game) -> None:
    state = game([REGENERATION])
    state.creatures["wolf"].hp = HURT_HP
    state, events = apply(state, SimpleChoice(type="end_turn"))
    (healed,) = _healed(events, "wolf")
    assert healed.amount == 3
    assert state.creatures["wolf"].hp == HURT_HP + 3


def test_turn_start_damage_over_time_can_end_the_encounter(game: Game) -> None:
    state = game(conditions=[BURNING])
    wolf = state.creatures["wolf"]
    wolf.hp = 3
    wolf.conditions.append(ActiveCondition(condition="burning", source="test"))
    state, events = apply(state, SimpleChoice(type="end_turn"))
    assert state.creatures["wolf"].dead
    assert state.outcome is not None
    assert state.outcome.winner == "a"
    assert state.pending is None
    assert TurnEnded(actor="wolf") not in events


def test_creature_dropped_at_turn_start_rolls_no_death_save(game: Game) -> None:
    state = game(conditions=[BURNING])
    aria = state.creatures["aria"]
    aria.hp = 3
    aria.conditions.append(ActiveCondition(condition="burning", source="test"))
    state, _ = apply(state, SimpleChoice(type="end_turn"))
    state, events = apply(state, SimpleChoice(type="end_turn"))
    assert state.creatures["aria"].hp == 0
    assert not any(isinstance(event, DeathSaveRolled) for event in events)


def test_turn_end_trigger_runs_before_turn_end_expiry(game: Game) -> None:
    state = game(conditions=[GLOWING])
    aria = state.creatures["aria"]
    aria.hp = HURT_HP
    aria.conditions.append(
        ActiveCondition(condition="glowing", source="test", end=ConditionEndPoint(of="aria", at="end", round=1))
    )
    state, events = apply(state, SimpleChoice(type="end_turn"))
    (healed,) = _healed(events, "aria")
    assert healed.amount == 2
    assert events.index(healed) < events.index(ConditionRemoved(target="aria", condition="glowing"))


@pytest.mark.parametrize(("removed", "heals"), [("blessed", 1), ("prone", 0)])
def test_condition_ended_trigger_filters_by_condition(game: Game, removed: str, heals: int) -> None:
    state = game([RELIEF_AFTER_BLESS])
    wolf = state.creatures["wolf"]
    wolf.hp = HURT_HP
    wolf.conditions = [
        ActiveCondition(condition="blessed", source="test"),
        ActiveCondition(condition="prone", source="test"),
    ]
    events: list[Event] = []
    remove_conditions(state, wolf, lambda active: active.condition != removed, events)
    assert len(_healed(events, "wolf")) == heals


@pytest.mark.parametrize(("blessed", "heals"), [(True, 1), (False, 0)])
def test_trigger_predicate_filters(game: Game, blessed: bool, heals: int) -> None:
    state = game([BLESSED_REGENERATION])
    wolf = state.creatures["wolf"]
    wolf.hp = HURT_HP
    if blessed:
        wolf.conditions.append(ActiveCondition(condition="blessed", source="test"))
    events: list[Event] = []
    fire(state, "turn_start", wolf, None, HookContext(), events)
    assert len(_healed(events, "wolf")) == heals


@pytest.mark.parametrize("hook", ["turn_start", "took_damage", "condition_ended"])
def test_dead_owner_fires_nothing(game: Game, hook: Hook) -> None:
    trigger = TriggerDef.model_validate({"on": hook, "effects": [{"type": "heal", "amount": 3}]})
    state = game([trigger])
    wolf = state.creatures["wolf"]
    wolf.hp = 0
    wolf.dead = True
    events: list[Event] = []
    fire(state, hook, wolf, None, HookContext(), events)
    assert events == []


@pytest.mark.parametrize(("hook", "heals"), [("turn_start", 0), ("took_damage", 1), ("condition_ended", 1)])
def test_unconscious_owner_fires_only_damage_and_condition_hooks(game: Game, hook: Hook, heals: int) -> None:
    trigger = TriggerDef.model_validate({"on": hook, "effects": [{"type": "heal", "amount": 3}]})
    state = game()
    aria = state.creatures["aria"]
    aria.triggers.append(SourcedTrigger(source="test", trigger=trigger))
    aria.hp = 0
    events: list[Event] = []
    fire(state, hook, aria, None, HookContext(), events)
    assert len(_healed(events, "aria")) == heals


def test_damage_variable_in_trigger_expression(game: Game) -> None:
    state = game([LIFE_STEAL])
    wolf = state.creatures["wolf"]
    wolf.hp = HURT_HP
    events: list[Event] = []
    fire(state, "dealt_damage", wolf, state.creatures["aria"], HookContext(damage=6), events)
    (healed,) = _healed(events, "wolf")
    assert healed.amount == 3


def test_damage_variable_in_a_trigger_save_dc(game: Game) -> None:
    shock = TriggerDef.model_validate(
        {
            "on": "took_damage",
            "target": "other",
            "effects": [{"type": "save", "ability": "con", "dc": "damage // 2", "on_failure": []}],
        }
    )
    state = game([shock])
    events: list[Event] = []
    fire(state, "took_damage", state.creatures["wolf"], state.creatures["aria"], HookContext(damage=24), events)
    (rolled,) = [event for event in events if isinstance(event, SavingThrowRolled)]
    assert rolled.dc == 12


THORNS = TriggerDef.model_validate(
    {
        "on": "took_damage",
        "when": {"type": "attack_is_melee"},
        "target": "other",
        "effects": [{"type": "damage", "amount": 2, "damage_type": "piercing"}],
    }
)
LIFE_STEAL_FULL = TriggerDef.model_validate({"on": "dealt_damage", "effects": [{"type": "heal", "amount": "damage"}]})
HEAL_ON_ATTACK = TriggerDef.model_validate({"on": "made_attack", "effects": [{"type": "heal", "amount": 2}]})
THORNY_HP = 30
HIT = 15
MISS = 1
LONGSWORD_DIE = 4
FAIL = 1
DUEL_ROWS = ["#########", "#.......#", "#.......#", "#.......#", "#########"]


MakeMonster = Callable[..., MonsterDef]


@pytest.fixture
def monster() -> MakeMonster:
    """Build a test monster: AC 10, 30 HP, a 10-damage claw that knocks prone, a 3-damage spit, and `triggers`."""

    def build(
        monster_id: str,
        triggers: Sequence[TriggerDef],
        *,
        resistances: Sequence[DamageType] = (),
        immunities: Sequence[DamageType] = (),
    ) -> MonsterDef:
        return MonsterDef.model_validate(
            {
                "id": monster_id,
                "name": monster_id.title(),
                "creature_type": "plant",
                "ac": 10,
                "hp": THORNY_HP,
                "speed_ft": 30,
                "abilities": {"str": 10, "dex": 10, "con": 10, "int": 10, "wis": 10, "cha": 10},
                "proficiency_bonus": 2,
                "resistances": list(resistances),
                "immunities": list(immunities),
                "traits": [{"id": f"{monster_id}_trait", "name": "Trait", "description": "Test", "triggers": triggers}],
                "attacks": [
                    {
                        "id": "claw",
                        "name": "Claw",
                        "kind": "melee",
                        "to_hit": 5,
                        "damage": "10",
                        "damage_type": "slashing",
                        "on_hit": [{"type": "apply_condition", "condition": "prone"}],
                    },
                    {
                        "id": "spit",
                        "name": "Spit",
                        "kind": "ranged",
                        "to_hit": 5,
                        "normal_range_ft": 30,
                        "long_range_ft": 60,
                        "damage": "3",
                        "damage_type": "acid",
                    },
                ],
            }
        )

    return build


@pytest.fixture
def thorny(monster: MakeMonster) -> MonsterDef:
    """A test monster that deals 2 piercing damage back to a melee attacker that damages it."""
    return monster("thorny", [THORNS])


def _attack(state: GameState, attacker: str, target: str, attack: str, rolls: Sequence[int]) -> list[Event]:
    state.dice.forced.extend(rolls)
    profile = next(profile for profile in attack_profiles(state.creatures[attacker]) if profile.id == attack)
    events: list[Event] = []
    resolve_attack(state, state.creatures[attacker], state.creatures[target], profile, events)
    return events


def _damage(events: list[Event]) -> list[tuple[str, str, int]]:
    return [(event.target, event.source, event.amount) for event in events if isinstance(event, DamageDealt)]


def test_thorns_hits_a_melee_attacker(arena: Arena, thorny: MonsterDef) -> None:
    members = [("a", "aria", "character", "aria", (1, 1)), ("b", "thorny", "monster", "thorny", (2, 1))]
    state, _ = arena(DUEL_ROWS, members, forced_rolls=[20, 1, HIT, LONGSWORD_DIE], monsters={"thorny": thorny})
    state, events = apply(state, AttackChoice(attack="longsword", target="thorny"))
    assert _damage(events) == [("thorny", "aria", LONGSWORD_DIE + 3), ("aria", "thorny", 2)]
    assert state.creatures["aria"].hp == state.creatures["aria"].max_hp - 2


def test_thorns_ignores_a_ranged_attack(arena: Arena, thorny: MonsterDef) -> None:
    members = [("a", "spitter", "monster", "thorny", (1, 1)), ("b", "thorny", "monster", "thorny", (5, 1))]
    state, _ = arena(DUEL_ROWS, members, forced_rolls=[20, 1], monsters={"thorny": thorny})
    events = _attack(state, "spitter", "thorny", "spit", [HIT])
    assert _damage(events) == [("thorny", "spitter", 3)]


def test_thorns_ignores_a_save_spell(arena: Arena, thorny: MonsterDef) -> None:
    members = [("a", "wren", "character", "wren", (1, 1)), ("b", "thorny", "monster", "thorny", (2, 1))]
    state, _ = arena(DUEL_ROWS, members, forced_rolls=[20, 1, 2, 2, 2, FAIL], monsters={"thorny": thorny})
    state, _ = apply(state, CastChoice(spell="burning_hands", slot=1))
    state, events = apply(state, AimChoice(at=(2, 1)))
    assert _damage(events) == [("thorny", "wren", 6)]
    assert state.creatures["wren"].hp == state.creatures["wren"].max_hp


def test_thorns_answers_an_opportunity_attack(arena: Arena, thorny: MonsterDef) -> None:
    members = [("a", "aria", "character", "aria", (3, 2)), ("b", "thorny", "monster", "thorny", (4, 2))]
    state, _ = arena(DUEL_ROWS, members, forced_rolls=[1, 20, HIT, LONGSWORD_DIE], monsters={"thorny": thorny})
    state, _ = apply(state, MoveChoice(to=(6, 2)))
    assert state.pending is not None
    assert (state.pending.kind, state.pending.actor) == ("reaction", "aria")
    state, events = apply(state, OpportunityAttackChoice(attack="longsword", target="thorny"))
    assert _damage(events) == [("thorny", "aria", LONGSWORD_DIE + 3), ("aria", "thorny", 2)]
    assert state.creatures["aria"].hp == state.creatures["aria"].max_hp - 2


def test_two_thorny_creatures_do_not_loop(arena: Arena, thorny: MonsterDef) -> None:
    members = [("a", "thorny_1", "monster", "thorny", (1, 1)), ("b", "thorny_2", "monster", "thorny", (2, 1))]
    state, _ = arena(DUEL_ROWS, members, forced_rolls=[20, 1], monsters={"thorny": thorny})
    events = _attack(state, "thorny_1", "thorny_2", "claw", [HIT])
    assert _damage(events) == [("thorny_2", "thorny_1", 10), ("thorny_1", "thorny_2", 2)]


def test_thorns_can_kill_the_attacker(arena: Arena, thorny: MonsterDef, monster: MakeMonster) -> None:
    members = [("a", "clawer", "monster", "clawer", (1, 1)), ("b", "thorny", "monster", "thorny", (2, 1))]
    monsters = {"thorny": thorny, "clawer": monster("clawer", [])}
    state, _ = arena(DUEL_ROWS, members, forced_rolls=[20, 1], monsters=monsters)
    state.creatures["clawer"].hp = 1
    events = _attack(state, "clawer", "thorny", "claw", [HIT])
    assert state.creatures["clawer"].dead
    assert not any(isinstance(event, ConditionAdded) for event in events)


def test_life_steal_heals_by_damage_dealt(arena: Arena, monster: MakeMonster) -> None:
    members = [("a", "leech", "monster", "leech", (1, 1)), ("b", "stone", "monster", "stone", (2, 1))]
    monsters = {"leech": monster("leech", [LIFE_STEAL_FULL]), "stone": monster("stone", [], resistances=["slashing"])}
    state, _ = arena(DUEL_ROWS, members, forced_rolls=[20, 1], monsters=monsters)
    state.creatures["leech"].hp = HURT_HP
    events = _attack(state, "leech", "stone", "claw", [HIT])
    (healed,) = _healed(events, "leech")
    assert healed.amount == 5
    assert state.creatures["stone"].hp == THORNY_HP - 5


def test_zero_damage_fires_nothing(arena: Arena, monster: MakeMonster) -> None:
    immune = monster("immune", [THORNS], immunities=["slashing"])
    members = [("a", "aria", "character", "aria", (1, 1)), ("b", "immune", "monster", "immune", (2, 1))]
    state, _ = arena(DUEL_ROWS, members, forced_rolls=[20, 1, HIT, LONGSWORD_DIE], monsters={"immune": immune})
    state, events = apply(state, AttackChoice(attack="longsword", target="immune"))
    assert _damage(events) == [("immune", "aria", 0)]
    assert state.creatures["aria"].hp == state.creatures["aria"].max_hp


def test_made_attack_fires_on_a_miss(arena: Arena, thorny: MonsterDef, monster: MakeMonster) -> None:
    members = [("a", "eager", "monster", "eager", (1, 1)), ("b", "thorny", "monster", "thorny", (2, 1))]
    monsters = {"thorny": thorny, "eager": monster("eager", [HEAL_ON_ATTACK])}
    state, _ = arena(DUEL_ROWS, members, forced_rolls=[20, 1], monsters=monsters)
    state.creatures["eager"].hp = HURT_HP
    events = _attack(state, "eager", "thorny", "claw", [MISS])
    assert _damage(events) == []
    (healed,) = _healed(events, "eager")
    assert healed.amount == 2


def test_trigger_that_removes_its_own_condition_does_not_stop_the_next(game: Game) -> None:
    fading = ConditionDef(
        id="fading",
        name="Fading",
        description="Ends itself and heals 3 at the start of the turn",
        triggers=[
            TriggerDef.model_validate(
                {"on": "turn_start", "effects": [{"type": "remove_condition", "conditions": ["fading"]}]}
            ),
            TriggerDef.model_validate({"on": "turn_start", "effects": [{"type": "heal", "amount": 3}]}),
        ],
    )
    state = game(conditions=[fading])
    wolf = state.creatures["wolf"]
    wolf.hp = HURT_HP
    wolf.conditions.append(ActiveCondition(condition="fading", source="test"))
    events: list[Event] = []
    fire(state, "turn_start", wolf, None, HookContext(), events)
    assert ConditionRemoved(target="wolf", condition="fading") in events
    assert len(_healed(events, "wolf")) == 1


def test_condition_ended_trigger_on_the_ended_condition_fires_once(game: Game) -> None:
    selfend = ConditionDef(
        id="selfend",
        name="Self end",
        description="Heals 2 when it ends",
        triggers=[
            TriggerDef.model_validate(
                {"on": "condition_ended", "condition": "selfend", "effects": [{"type": "heal", "amount": 2}]}
            )
        ],
    )
    state = game(conditions=[selfend])
    wolf = state.creatures["wolf"]
    wolf.hp = HURT_HP
    wolf.conditions.append(ActiveCondition(condition="selfend", source="test"))
    events: list[Event] = []
    remove_conditions(state, wolf, lambda active: active.condition != "selfend", events)
    (healed,) = _healed(events, "wolf")
    assert healed.amount == 2


def test_thorns_fires_once_per_hit_when_the_attack_has_a_damage_rider(
    arena: Arena, thorny: MonsterDef, monster: MakeMonster
) -> None:
    barbed_claw = (
        monster("barbed", [])
        .attacks[0]
        .model_copy(update={"on_hit": [DamageEffect(type="damage", amount="4", damage_type="fire")]})
    )
    barbed = monster("barbed", []).model_copy(update={"attacks": [barbed_claw]})
    members = [("a", "barbed", "monster", "barbed", (1, 1)), ("b", "thorny", "monster", "thorny", (2, 1))]
    state, _ = arena(DUEL_ROWS, members, forced_rolls=[20, 1], monsters={"thorny": thorny, "barbed": barbed})
    events = _attack(state, "barbed", "thorny", "claw", [HIT])
    assert _damage(events) == [("thorny", "barbed", 10), ("barbed", "thorny", 2), ("thorny", "barbed", 4)]


def test_turn_start_trigger_keeps_its_budget_change(game: Game) -> None:
    extra_action = TriggerDef.model_validate({"on": "turn_start", "effects": [{"type": "grant_action"}]})
    state = game([extra_action])
    state, _ = apply(state, SimpleChoice(type="end_turn"))
    assert state.current_actor.id == "wolf"
    assert state.creatures["wolf"].budget.actions == 2


def test_dying_creature_that_cannot_choose_ends_its_turn_with_marks_cleared(arena: Arena, monster: MakeMonster) -> None:
    members = [*MEMBERS, ("b", "wolf_2", "monster", "wolf_2", (5, 1))]
    state, _ = arena(ROWS, members, forced_rolls=[20, 1, 5], monsters={"wolf_2": monster("wolf_2", [])})
    assert state.turn_order[1] == "wolf_2"
    wolf = state.creatures["wolf_2"]
    wolf.hp = 0
    wolf.add_mark("took_damage")
    state.dice.forced.append(FAIL)
    state, events = apply(state, SimpleChoice(type="end_turn"))
    assert TurnEnded(actor="wolf_2") in events
    assert state.creatures["wolf_2"].marks == []


def test_turn_start_trigger_that_changes_speed_changes_the_movement(game: Game) -> None:
    sluggish = ConditionDef(
        id="sluggish",
        name="Sluggish",
        description="Speed down by 10",
        rules=[Rule(affects="speed", scope="self", add=-10)],
    )
    slow_down = TriggerDef.model_validate(
        {"on": "turn_start", "effects": [{"type": "apply_condition", "condition": "sluggish"}]}
    )
    state = game([slow_down], conditions=[sluggish])
    wolf_speed = state.creatures["wolf"].speed_ft
    state, _ = apply(state, SimpleChoice(type="end_turn"))
    assert state.creatures["wolf"].budget.movement_left_ft == wolf_speed - 10
