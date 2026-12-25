from collections.abc import Callable

import pytest

from dnd.engine import apply
from dnd.engine.choices import PendingChoice, SimpleChoice, UseChoice, UseOption
from dnd.engine.combat import heal, take_damage
from dnd.engine.events import (
    ActionTaken,
    ConditionAdded,
    ConditionRemoved,
    CreatureDowned,
    DeathSaveRolled,
    Event,
    Healed,
    ResourceSpent,
    TurnEnded,
    TurnStarted,
)
from dnd.engine.options import turn_options
from dnd.engine.state import GameState

Arena = Callable[..., tuple[GameState, list[Event]]]

ROWS = ["########", "#......#", "#......#", "#......#", "########"]
PARTY = [
    ("hero", "aria", "character", "aria", (2, 2)),
    ("hero", "bram", "character", "bram", (3, 2)),
    ("foe", "wolf", "monster", "wolf", (6, 3)),
]
WOLF_THEN_ARIA = [5, 1, 20]  # wolf, aria, bram
BRAM_FIRST = [1, 20, 1]  # bram, wolf, aria
ARIA_FIRST = [20, 1, 1]


def _of[T](events: list[Event], kind: type[T]) -> list[T]:
    return [event for event in events if isinstance(event, kind)]


def _conditions(state: GameState, creature_id: str) -> list[str]:
    return [active.condition for active in state.creatures[creature_id].conditions]


def _drop(state: GameState, creature_id: str) -> list[Event]:
    creature = state.creatures[creature_id]
    events: list[Event] = []
    take_damage(state, creature, creature.hp, False, events)
    return events


def _refresh_pending(state: GameState) -> None:
    actor = state.current_actor
    state.pending = PendingChoice(actor=actor.id, kind="turn", options=turn_options(state, actor))


def _use_option(state: GameState, action: str) -> UseOption | None:
    assert state.pending is not None
    return next((o for o in state.pending.options if isinstance(o, UseOption) and o.action == action), None)


def test_character_at_zero_falls_unconscious_and_prone(arena: Arena) -> None:
    state, _ = arena(ROWS, PARTY, forced_rolls=WOLF_THEN_ARIA)
    aria = state.creatures["aria"]
    aria.death_saves.failures = 1
    events = _drop(state, "aria")
    assert (aria.hp, aria.dead) == (0, False)
    assert _conditions(state, "aria") == ["unconscious", "prone"]
    assert {active.source for active in aria.conditions} == {"dying"}
    assert aria.death_saves.failures == 0
    assert events == [
        ConditionAdded(target="aria", condition="unconscious"),
        ConditionAdded(target="aria", condition="prone"),
        CreatureDowned(target="aria", dead=False),
    ]


def test_massive_damage_kills_outright(arena: Arena) -> None:
    state, _ = arena(ROWS, PARTY, forced_rolls=WOLF_THEN_ARIA)
    aria = state.creatures["aria"]
    aria.hp = 5
    events: list[Event] = []
    take_damage(state, aria, 5 + aria.max_hp, False, events)
    assert (aria.hp, aria.dead) == (0, True)
    assert aria.conditions == []
    assert events == [CreatureDowned(target="aria", dead=True)]


@pytest.mark.parametrize(
    ("forced", "successes", "failures", "outcome"),
    [([10], 1, 0, "continue"), ([5], 0, 1, "continue"), ([1], 0, 2, "continue"), ([20], 0, 0, "revived")],
)
def test_death_save_results(arena: Arena, forced: list[int], successes: int, failures: int, outcome: str) -> None:
    state, _ = arena(ROWS, PARTY, forced_rolls=[*WOLF_THEN_ARIA, *forced])
    _drop(state, "aria")
    state, events = apply(state, SimpleChoice(type="end_turn"))
    aria = state.creatures["aria"]
    rolled = _of(events, DeathSaveRolled)
    assert rolled == [
        DeathSaveRolled(actor="aria", roll=forced[0], successes=successes, failures=failures, outcome=outcome)  # type: ignore[arg-type]
    ]
    assert (aria.death_saves.successes, aria.death_saves.failures) == (successes, failures)
    assert state.pending is not None
    if outcome == "revived":
        assert aria.hp == 1
        assert _conditions(state, "aria") == ["prone"]
        assert ConditionRemoved(target="aria", condition="unconscious") in events
        assert (state.pending.actor, state.pending.kind) == ("aria", "turn")
        assert "stand_up" in [option.type for option in state.pending.options]
    else:
        assert TurnEnded(actor="aria") in events
        assert state.pending.actor == "bram"


def test_three_successes_stabilise_and_stop_rolling(arena: Arena) -> None:
    state, _ = arena(ROWS, PARTY, forced_rolls=[*WOLF_THEN_ARIA, 10, 10, 10])
    _drop(state, "aria")
    outcomes: list[str] = []
    for _ in range(3):
        state, events = apply(state, SimpleChoice(type="end_turn"))  # wolf
        outcomes.extend(rolled.outcome for rolled in _of(events, DeathSaveRolled))
        state, _ = apply(state, SimpleChoice(type="end_turn"))  # bram
    assert outcomes == ["continue", "continue", "stable"]
    aria = state.creatures["aria"]
    assert (aria.death_saves.stable, aria.hp, aria.dead) == (True, 0, False)
    aria.budget.reaction_available = False
    state, events = apply(state, SimpleChoice(type="end_turn"))
    assert _of(events, DeathSaveRolled) == []
    assert not any(isinstance(event, TurnStarted | TurnEnded) and event.actor == "aria" for event in events)
    assert state.creatures["aria"].budget.reaction_available is True
    assert state.pending is not None
    assert state.pending.actor == "bram"


def test_three_failures_kill(arena: Arena) -> None:
    state, _ = arena(ROWS, PARTY, forced_rolls=[*WOLF_THEN_ARIA, 1, 5])
    _drop(state, "aria")
    state, _ = apply(state, SimpleChoice(type="end_turn"))
    state, _ = apply(state, SimpleChoice(type="end_turn"))
    state, events = apply(state, SimpleChoice(type="end_turn"))
    assert [rolled.outcome for rolled in _of(events, DeathSaveRolled)] == ["dead"]
    assert CreatureDowned(target="aria", dead=True) in events
    assert state.creatures["aria"].dead
    assert state.pending is not None
    assert state.pending.actor == "bram"


def test_damage_while_down_adds_failures_crit_adds_two(arena: Arena) -> None:
    state, _ = arena(ROWS, PARTY, forced_rolls=WOLF_THEN_ARIA)
    _drop(state, "aria")
    aria = state.creatures["aria"]
    aria.death_saves.stable = True
    events: list[Event] = []
    take_damage(state, aria, 0, True, events)
    assert (aria.death_saves.failures, aria.death_saves.stable) == (0, True)
    take_damage(state, aria, 3, False, events)
    assert (aria.death_saves.failures, aria.death_saves.stable, aria.dead) == (1, False, False)
    assert events == []
    take_damage(state, aria, 3, True, events)
    assert (aria.death_saves.failures, aria.dead) == (3, True)
    assert events == [CreatureDowned(target="aria", dead=True)]


def test_potion_wakes_unconscious_ally(arena: Arena) -> None:
    state, _ = arena(ROWS, PARTY, forced_rolls=[*BRAM_FIRST, 1, 1])
    _drop(state, "aria")
    state.creatures["aria"].death_saves.failures = 2
    _refresh_pending(state)
    potion = _use_option(state, "potion_of_healing")
    assert potion is not None
    assert potion.targets == ["bram", "aria"]
    state, events = apply(state, UseChoice(action="potion_of_healing", target="aria"))
    aria, bram = state.creatures["aria"], state.creatures["bram"]
    assert aria.hp == 4
    assert _conditions(state, "aria") == ["prone"]
    assert aria.death_saves.failures == 0
    assert bram.items == {}
    assert bram.budget.actions == 0
    assert events == [
        ActionTaken(actor="bram", action="potion_of_healing"),
        Healed(target="aria", source="bram", amount=4, rolled=4, dice=[1, 1]),
        ConditionRemoved(target="aria", condition="unconscious"),
    ]
    assert _use_option(state, "potion_of_healing") is None


def test_potion_not_offered_to_distant_ally(arena: Arena) -> None:
    state, _ = arena(ROWS, PARTY, forced_rolls=BRAM_FIRST)
    state.creatures["aria"].position = (6, 1)
    _refresh_pending(state)
    potion = _use_option(state, "potion_of_healing")
    assert potion is not None
    assert potion.targets == ["bram"]


def test_cannot_heal_dead(arena: Arena) -> None:
    state, _ = arena(ROWS, PARTY, forced_rolls=BRAM_FIRST)
    aria = state.creatures["aria"]
    aria.hp = 0
    aria.dead = True
    events: list[Event] = []
    heal(state, aria, 5, events, source="bram")
    assert (aria.hp, events) == (0, [])


def test_heal_caps_at_max_hp(arena: Arena) -> None:
    state, _ = arena(ROWS, PARTY, forced_rolls=BRAM_FIRST)
    aria = state.creatures["aria"]
    aria.hp = aria.max_hp - 2
    events: list[Event] = []
    heal(state, aria, 5, events, source="bram", dice=[3])
    assert aria.hp == aria.max_hp
    assert events == [Healed(target="aria", source="bram", amount=2, rolled=5, dice=[3])]


@pytest.mark.parametrize(
    ("budget_field", "value", "expected"),
    [
        (None, None, ["second_wind", "action_surge"]),
        ("bonus_actions", 0, ["action_surge"]),
        ("actions", 0, ["second_wind", "action_surge"]),
    ],
)
def test_use_options_need_budget_for_cost(
    arena: Arena, budget_field: str | None, value: int | None, expected: list[str]
) -> None:
    state, _ = arena(ROWS, PARTY, forced_rolls=ARIA_FIRST)
    if budget_field is not None:
        setattr(state.creatures["aria"].budget, budget_field, value)
    _refresh_pending(state)
    assert state.pending is not None
    uses = [option for option in state.pending.options if isinstance(option, UseOption)]
    assert [option.action for option in uses] == expected
    assert all(option.targets == ["aria"] for option in uses)


def test_use_spends_resource_and_is_not_offered_again(arena: Arena) -> None:
    state, _ = arena(ROWS, PARTY, forced_rolls=ARIA_FIRST)
    state, events = apply(state, UseChoice(action="action_surge", target="aria"))
    aria = state.creatures["aria"]
    assert (aria.resources["action_surge"], aria.budget.actions) == (0, 2)
    assert events == [
        ResourceSpent(actor="aria", resource="action_surge", remaining=0),
        ActionTaken(actor="aria", action="action_surge"),
    ]
    assert _use_option(state, "action_surge") is None


def test_damage_to_stable_creature_restarts_death_saves(arena: Arena) -> None:
    state, _ = arena(ROWS, PARTY, forced_rolls=[*WOLF_THEN_ARIA, 10, 10, 10, 5])
    _drop(state, "aria")
    for _ in range(3):
        state, _ = apply(state, SimpleChoice(type="end_turn"))
        state, _ = apply(state, SimpleChoice(type="end_turn"))
    aria = state.creatures["aria"]
    assert aria.death_saves.stable
    take_damage(state, aria, 1, False, [])
    state, events = apply(state, SimpleChoice(type="end_turn"))
    assert _of(events, DeathSaveRolled) == [
        DeathSaveRolled(actor="aria", roll=5, successes=0, failures=2, outcome="continue")
    ]
    saves = state.creatures["aria"].death_saves
    assert (saves.stable, saves.successes, saves.failures) == (False, 0, 2)


def test_massive_damage_while_down_kills(arena: Arena) -> None:
    state, _ = arena(ROWS, PARTY, forced_rolls=WOLF_THEN_ARIA)
    _drop(state, "aria")
    aria = state.creatures["aria"]
    assert aria.max_hp == 28
    events: list[Event] = []
    take_damage(state, aria, 28, False, events)
    assert aria.dead
    assert events == [CreatureDowned(target="aria", dead=True)]
