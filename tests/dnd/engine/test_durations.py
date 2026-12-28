from collections.abc import Callable

import pytest

from dnd.content import RoundsUntil
from dnd.engine import apply
from dnd.engine.choices import SimpleChoice
from dnd.engine.durations import end_point, instance_for, turn_boundary
from dnd.engine.events import ConditionRemoved, Event
from dnd.engine.state import ActiveCondition, GameState

Arena = Callable[..., tuple[GameState, list[Event]]]

ROWS = ["########", "#......#", "########"]
TRIO = [
    ("a", "a", "character", "aria", (1, 1)),
    ("a", "b", "character", "bram", (2, 1)),
    ("b", "c", "monster", "wolf", (6, 1)),
]
A_B_C = [20, 15, 1]


@pytest.fixture
def state(arena: Arena) -> GameState:
    built, _ = arena(ROWS, TRIO, forced_rolls=A_B_C)
    assert built.turn_order == ["a", "b", "c"]
    return built


@pytest.mark.parametrize(
    ("current", "of", "boundary", "expected_round"),
    [
        (0, "a", "start", 2),  # own next start
        (0, "a", "end", 2),  # "end of your next turn" is never the end of this turn
        (0, "c", "start", 1),  # c still acts this round
        (1, "a", "start", 2),  # a already acted
    ],
)
def test_end_point(state: GameState, current: int, of: str, boundary: str, expected_round: int) -> None:
    state.turn_index = current
    assert end_point(state, of, boundary) == expected_round  # type: ignore[arg-type]


def test_rounds_end_at_the_casters_start(state: GameState) -> None:
    instance = instance_for(
        state,
        RoundsUntil(type="rounds", rounds=10),
        condition="blessed",
        source="spell",
        caster=state.creatures["a"],
        target=state.creatures["b"],
    )
    assert (instance.ends_of, instance.ends_at, instance.ends_round) == ("a", "start", 11)


def test_dodge_ends_at_start_of_own_next_turn(state: GameState) -> None:
    state, _ = apply(state, SimpleChoice(type="dodge"))
    (dodging,) = state.creatures["a"].conditions
    assert (dodging.ends_of, dodging.ends_at, dodging.ends_round) == ("a", "start", 2)


def test_turn_boundary_removes_only_matching_instances(state: GameState) -> None:
    holder = state.creatures["b"]
    holder.conditions = [
        ActiveCondition(condition="x", source="s", ends_of="a", ends_at="start", ends_round=1),
        ActiveCondition(condition="y", source="s", ends_of="a", ends_at="end", ends_round=1),
        ActiveCondition(condition="z", source="s", ends_of="c", ends_at="start", ends_round=1),
    ]
    events: list[Event] = []
    turn_boundary(state, state.creatures["a"], "start", events)
    assert [c.condition for c in holder.conditions] == ["y", "z"]
    assert events == [ConditionRemoved(target="b", condition="x")]


def test_boundaries_run_on_skipped_turns(state: GameState) -> None:
    dying = state.creatures["b"]
    dying.hp = 0
    dying.conditions = [ActiveCondition(condition="x", source="s", ends_of="b", ends_at="end", ends_round=1)]
    state, events = apply(state, SimpleChoice(type="end_turn"))
    assert all(c.condition != "x" for c in state.creatures["b"].conditions)
    assert ConditionRemoved(target="b", condition="x") in events
