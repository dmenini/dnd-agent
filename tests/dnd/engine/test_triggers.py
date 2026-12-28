from collections.abc import Callable, Sequence

import pytest

from dnd.content import ConditionDef, ContentDB, FeatureDef, Hook, TriggerDef
from dnd.engine import apply, new_game
from dnd.engine.choices import SimpleChoice
from dnd.engine.durations import remove_conditions
from dnd.engine.events import ConditionRemoved, DeathSaveRolled, Event, Healed, TurnEnded
from dnd.engine.state import ActiveCondition, ConditionEndPoint, GameState, SourcedTrigger
from dnd.engine.triggers import HookContext, fire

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
