"""Turn flow, death saves and the end of the encounter."""

from typing import Literal

from dnd.engine.choices import PendingChoice
from dnd.engine.combat import DEATH_SAVES_NEEDED, remove_unconscious
from dnd.engine.durations import end_linked_on_death, turn_boundary
from dnd.engine.events import (
    CreatureDowned,
    DeathSaveRolled,
    EncounterEnded,
    Event,
    TurnEnded,
    TurnStarted,
)
from dnd.engine.options import turn_options
from dnd.engine.predicates import commanded_summons
from dnd.engine.sightings import update_sightings
from dnd.engine.state import Creature, GameState, Outcome, TurnBudget
from dnd.engine.stats import speed_ft
from dnd.engine.stealth import find_hidden
from dnd.engine.triggers import HookContext, fire

DeathSaveOutcome = Literal["continue", "stable", "dead"]

_CRITICAL_FAIL = 1
_SAVE_DC = 10
_REVIVE = 20


def check_encounter_end(state: GameState, events: list[Event]) -> bool:
    """End the encounter once a party has no conscious member; summons do not count. Return True if it is over."""
    if state.outcome is not None:
        return True
    update_sightings(state)
    for party in state.parties:
        if any(c.is_conscious for c in state.creatures.values() if c.party == party and c.summon is None):
            continue
        winner = next(other for other in state.parties if other != party)
        _end(state, events, Outcome(winner=winner, round=state.round))
        return True
    if state.round - state.last_contact_round > state.disengage_after_rounds:
        _end(state, events, Outcome(result="disengaged", winner=None, round=state.round))
        return True
    return False


def _end(state: GameState, events: list[Event], outcome: Outcome) -> None:
    state.outcome = outcome
    state.pending = None
    state.move_in_progress = None
    state.cast_in_progress = None
    events.append(EncounterEnded(result=outcome.result, winner=outcome.winner, round=outcome.round))


def _death_save(state: GameState, actor: Creature, events: list[Event]) -> bool:
    """Roll a death save. Return True if the actor was revived and takes its turn."""
    roll = state.dice.d20("normal").kept
    saves = actor.death_saves
    if roll == _REVIVE:
        actor.hp = 1
        saves.successes = saves.failures = 0
        events.append(DeathSaveRolled(actor=actor.id, roll=roll, successes=0, failures=0, outcome="revived"))
        remove_unconscious(state, actor, events)
        return True
    if roll >= _SAVE_DC:
        saves.successes += 1
    else:
        saves.failures = min(DEATH_SAVES_NEEDED, saves.failures + (2 if roll == _CRITICAL_FAIL else 1))
    saves.stable = saves.successes >= DEATH_SAVES_NEEDED
    actor.dead = saves.failures >= DEATH_SAVES_NEEDED
    outcome: DeathSaveOutcome = "dead" if actor.dead else "stable" if saves.stable else "continue"
    events.append(
        DeathSaveRolled(actor=actor.id, roll=roll, successes=saves.successes, failures=saves.failures, outcome=outcome)
    )
    if actor.dead:
        events.append(CreatureDowned(target=actor.id, dead=True))
        end_linked_on_death(state, actor, events)
    return False


def _skips_turn(actor: Creature) -> bool:
    """Dead, stable and vanished creatures have no turn: no turn events, no choice."""
    return actor.dead or actor.gone or actor.death_saves.stable


def _begin_turn(state: GameState, events: list[Event]) -> bool:
    """Run start-of-turn effects. Return True if the actor must choose, False if its turn is skipped or over.

    Every creature's per-turn budget is restored at the start of its turn, even when the turn is skipped.
    """
    find_hidden(state, events)
    actor = state.current_actor
    skipped = _skips_turn(actor)
    if not skipped:
        events.append(TurnStarted(actor=actor.id, round=state.round))
    turn_boundary(state, actor, "start", events)
    dying = actor.hp <= 0
    speed_at_reset = speed_ft(state, actor)
    actor.budget = TurnBudget(movement_left_ft=speed_at_reset)  # before the triggers, which may change it
    for summon in commanded_summons(state, actor):  # a commanded summon has no turn: it acts on its owner's
        summon.budget = TurnBudget(movement_left_ft=speed_ft(state, summon))
    fire(state, "turn_start", actor, None, HookContext(), events)
    revived = not skipped and actor.hp <= 0 and dying and _death_save(state, actor, events)
    # a trigger or a revival can change the speed after the reset: carry the difference into the movement
    actor.budget.movement_left_ft = max(0, actor.budget.movement_left_ft + speed_ft(state, actor) - speed_at_reset)
    choosing = not skipped and (actor.hp > 0 or revived)
    if choosing:
        state.pending = PendingChoice(actor=actor.id, kind="turn", options=turn_options(state, actor))
    return choosing


def _advance(state: GameState) -> None:
    state.turn_index += 1
    if state.turn_index >= len(state.turn_order):
        state.turn_index = 0
        state.round += 1


def start_turn(state: GameState, events: list[Event]) -> None:
    for _ in state.turn_order:
        if check_encounter_end(state, events):
            return
        actor = state.current_actor
        skipped = _skips_turn(actor)
        if _begin_turn(state, events):
            return
        if not skipped and not actor.is_conscious and check_encounter_end(state, events):
            return  # turn start triggers dropped the actor and ended the encounter
        actor.marks.clear()  # an actor that cannot choose is not conscious, so it fires no turn_end triggers
        turn_boundary(state, actor, "end", events)
        if not skipped:
            events.append(TurnEnded(actor=actor.id))
        _advance(state)
    state.pending = None


def end_turn(state: GameState, events: list[Event]) -> None:
    fire(state, "turn_end", state.current_actor, None, HookContext(), events)
    state.current_actor.marks.clear()
    turn_boundary(state, state.current_actor, "end", events)
    events.append(TurnEnded(actor=state.current_actor.id))
    _advance(state)
    start_turn(state, events)
