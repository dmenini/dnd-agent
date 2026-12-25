from collections.abc import Callable

import pytest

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
