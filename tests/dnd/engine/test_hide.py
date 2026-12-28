from collections.abc import Callable

import pytest

from dnd.content import ContentDB
from dnd.engine import apply, new_game
from dnd.engine.abilities import ability_mod
from dnd.engine.checks import passive_score
from dnd.engine.choices import AttackChoice, IllegalChoice, SimpleChoice, SimpleOption
from dnd.engine.durations import add_condition
from dnd.engine.events import AbilityCheckRolled, AttackRolled, ConditionRemoved, Event
from dnd.engine.predicates import condition_ids
from dnd.engine.state import ActiveCondition, GameState
from dnd.engine.stealth import find_hidden, is_hidden

OPEN_ROWS = ["#######", "#.....#", "#######"]
WALLED_ROWS = ["#######", "#..#..#", "#######"]
CONCEALED_ROWS = ["#######", "#,....#", "#######"]
MEMBERS = [("a", "bram", "character", "bram", (1, 1)), ("b", "wolf", "monster", "wolf", (5, 1))]
BRAM_FIRST = [20, 1]
STEALTH_ROLL = 12
PROFICIENCY = 2
LOW_DC = 1
NEVER_FOUND_DC = 100
FOUND_ROLL = 15
MISS_ROLL = 1


@pytest.fixture
def hide_game(arena_content: Callable[..., ContentDB]) -> Callable[[list[str]], GameState]:
    def build(rows: list[str]) -> GameState:
        content = arena_content(rows, MEMBERS)
        bram = content.characters["bram"].model_copy(update={"skills": ["stealth"]})
        state, _ = new_game(content.extend(characters={"bram": bram}), "arena", 1, forced_rolls=BRAM_FIRST)
        assert state.current_actor.id == "bram"
        return state

    return build


def _hide_offered(state: GameState) -> bool:
    assert state.pending is not None
    return any(isinstance(option, SimpleOption) and option.type == "hide" for option in state.pending.options)


def _make_hidden(state: GameState, dc: int) -> None:
    bram = state.creatures["bram"]
    add_condition(state, bram, ActiveCondition(condition="hidden", source="bram", stealth_dc=dc), [])


@pytest.mark.parametrize(
    ("rows", "offered"),
    [(WALLED_ROWS, True), (OPEN_ROWS, False), (CONCEALED_ROWS, True)],
    ids=["no_los", "seen", "concealed"],
)
def test_hide_offered_only_when_unseen_or_concealed(
    hide_game: Callable[[list[str]], GameState], rows: list[str], offered: bool
) -> None:
    assert _hide_offered(hide_game(rows)) is offered


def test_hide_without_option_is_illegal(hide_game: Callable[[list[str]], GameState]) -> None:
    state = hide_game(OPEN_ROWS)
    with pytest.raises(IllegalChoice):
        apply(state, SimpleChoice(type="hide"))


def test_hide_stores_stealth_total(hide_game: Callable[[list[str]], GameState]) -> None:
    state = hide_game(WALLED_ROWS)
    state.dice.forced.append(STEALTH_ROLL)
    after, events = apply(state, SimpleChoice(type="hide"))
    bram = after.creatures["bram"]
    expected = STEALTH_ROLL + ability_mod(bram.abilities["dex"]) + PROFICIENCY
    hidden = [active for active in bram.conditions if active.condition == "hidden"]
    assert [active.stealth_dc for active in hidden] == [expected]
    assert is_hidden(bram)
    assert any(isinstance(event, AbilityCheckRolled) and event.skill == "stealth" for event in events)
    assert bram.budget.actions == 0


@pytest.mark.parametrize(("offset", "found"), [(0, True), (1, False)], ids=["equal", "one_above"])
def test_found_when_passive_perception_meets_dc(
    hide_game: Callable[[list[str]], GameState], offset: int, found: bool
) -> None:
    state = hide_game(OPEN_ROWS)
    _make_hidden(state, passive_score(state, "wolf", "perception") + offset)
    events: list[Event] = []
    find_hidden(state, events)
    assert is_hidden(state.creatures["bram"]) is not found
    assert any(isinstance(event, ConditionRemoved) and event.condition == "hidden" for event in events) is found


def test_not_found_without_line_of_sight(hide_game: Callable[[list[str]], GameState]) -> None:
    state = hide_game(WALLED_ROWS)
    _make_hidden(state, LOW_DC)
    find_hidden(state, [])
    assert is_hidden(state.creatures["bram"])


def test_incapacitated_enemy_does_not_find(hide_game: Callable[[list[str]], GameState]) -> None:
    state = hide_game(OPEN_ROWS)
    _make_hidden(state, LOW_DC)
    add_condition(state, state.creatures["wolf"], ActiveCondition(condition="paralyzed", source="x"), [])
    find_hidden(state, [])
    assert is_hidden(state.creatures["bram"])


def test_found_check_runs_at_the_start_of_a_turn(hide_game: Callable[[list[str]], GameState]) -> None:
    state = hide_game(OPEN_ROWS)
    _make_hidden(state, LOW_DC)
    after, _ = apply(state, SimpleChoice(type="end_turn"))
    assert "hidden" not in condition_ids(after, after.creatures["bram"])


def test_attack_from_hiding_has_advantage(hide_game: Callable[[list[str]], GameState]) -> None:
    state = hide_game(OPEN_ROWS)
    _make_hidden(state, NEVER_FOUND_DC)
    state.dice.forced.extend([FOUND_ROLL, MISS_ROLL])
    _, events = apply(state, AttackChoice(attack="longbow", target="wolf"))
    roll = next(event for event in events if isinstance(event, AttackRolled))
    assert roll.d20.mode == "advantage"
    assert len(roll.d20.rolls) == 2
