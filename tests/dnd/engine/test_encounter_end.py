from collections.abc import Callable

import pytest
from pydantic import ValidationError

from dnd.engine import apply
from dnd.engine.choices import AttackChoice, IllegalChoice, SimpleChoice
from dnd.engine.events import EncounterEnded, Event, TurnStarted
from dnd.engine.state import GameState, Outcome

Arena = Callable[..., tuple[GameState, list[Event]]]

ROWS = ["########", "#......#", "#......#", "#......#", "########"]
DUEL = [("hero", "aria", "character", "aria", (2, 2)), ("foe", "wolf", "monster", "wolf", (3, 2))]


def _ended(events: list[Event]) -> list[EncounterEnded]:
    return [event for event in events if isinstance(event, EncounterEnded)]


def test_killing_last_enemy_ends_encounter(arena: Arena) -> None:
    state, _ = arena(ROWS, DUEL, forced_rolls=[20, 1, 20, 8, 8])
    state, events = apply(state, AttackChoice(attack="longsword", target="wolf"))
    assert state.creatures["wolf"].dead
    assert state.pending is None
    assert state.outcome == Outcome(winner="hero", round=1)
    assert _ended(events) == [EncounterEnded(winner="hero", round=1)]
    assert events[-1] == EncounterEnded(winner="hero", round=1)
    with pytest.raises(IllegalChoice, match="encounter is over"):
        apply(state, SimpleChoice(type="end_turn"))


def test_all_heroes_unconscious_is_a_loss(arena: Arena) -> None:
    state, _ = arena(ROWS, DUEL, forced_rolls=[1, 20, 15, 1, 1, 1])
    state.creatures["aria"].hp = 1
    state, events = apply(state, AttackChoice(attack="bite", target="aria"))
    aria = state.creatures["aria"]
    assert (aria.hp, aria.dead) == (0, False)
    assert state.pending is None
    assert state.outcome == Outcome(winner="foe", round=1)
    assert _ended(events) == [EncounterEnded(winner="foe", round=1)]
    with pytest.raises(IllegalChoice, match="encounter is over"):
        apply(state, SimpleChoice(type="end_turn"))


def test_encounter_over_at_turn_start_starts_no_turn(arena: Arena) -> None:
    state, _ = arena(ROWS, DUEL, forced_rolls=[20, 1])
    state.creatures["wolf"].dead = True
    state, events = apply(state, SimpleChoice(type="end_turn"))
    assert state.pending is None
    assert _ended(events) == [EncounterEnded(winner="hero", round=1)]
    assert not any(isinstance(event, TurnStarted) for event in events)


SEALED_ROWS = ["#########", "#...#...#", "#...#...#", "#########"]
SEALED = [("hero", "aria", "character", "aria", (1, 1)), ("foe", "wolf", "monster", "wolf", (5, 1))]
# The pillar at (5, 2) hides the wolf at (7, 2) from the hero at (1, 2); (3, 1) is in sight.
PILLAR_ROWS = ["#########", "#.......#", "#....#..#", "#.......#", "#########"]
PILLAR = [("hero", "aria", "character", "aria", (1, 2)), ("foe", "wolf", "monster", "wolf", (7, 2))]


@pytest.mark.parametrize("rounds", [1, 3])
def test_no_contact_ends_encounter_as_disengaged(arena: Arena, rounds: int) -> None:
    state, _ = arena(SEALED_ROWS, SEALED, forced_rolls=[20, 1], disengage_after_rounds=rounds)
    while state.outcome is None:
        state, events = apply(state, SimpleChoice(type="end_turn"))
    ended = EncounterEnded(result="disengaged", winner=None, round=rounds + 1)
    assert state.outcome == Outcome(result="disengaged", winner=None, round=rounds + 1)
    assert events[-1] == ended
    assert state.pending is None
    assert not any(isinstance(event, TurnStarted) and event.round == rounds + 1 for event in events)


def test_contact_resets_disengage_count(arena: Arena) -> None:
    state, _ = arena(PILLAR_ROWS, PILLAR, forced_rolls=[20, 1])
    while state.round < 2:
        state, _ = apply(state, SimpleChoice(type="end_turn"))
    state.creatures["wolf"].position = (3, 1)
    state, _ = apply(state, SimpleChoice(type="end_turn"))
    state.creatures["wolf"].position = (7, 2)
    while state.outcome is None:
        state, _ = apply(state, SimpleChoice(type="end_turn"))
    assert state.outcome == Outcome(result="disengaged", winner=None, round=6)


@pytest.mark.parametrize(
    "fields",
    [{"result": "disengaged", "winner": "hero", "round": 2}, {"result": "victory", "winner": None, "round": 2}],
)
def test_outcome_rejects_winner_mismatch(fields: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        Outcome.model_validate(fields)
    with pytest.raises(ValidationError):
        EncounterEnded.model_validate(fields)
