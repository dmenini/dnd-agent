"""Turn flow."""

from dnd.engine.choices import PendingChoice
from dnd.engine.events import ConditionRemoved, Event, TurnEnded, TurnStarted
from dnd.engine.options import turn_options
from dnd.engine.state import GameState, TurnBudget
from dnd.engine.stats import speed_ft


def _begin_turn(state: GameState, events: list[Event]) -> bool:
    """Run start-of-turn effects. Return True if the actor must choose, False if its turn is skipped."""
    actor = state.current_actor
    events.append(TurnStarted(actor=actor.id, round=state.round))
    for active in [c for c in actor.conditions if c.expires == "start_of_turn"]:
        actor.conditions.remove(active)
        events.append(ConditionRemoved(target=actor.id, condition=active.condition))
    actor.budget = TurnBudget(movement_left_ft=speed_ft(state, actor))
    if actor.dead or actor.death_saves.stable:
        return False
    state.pending = PendingChoice(actor=actor.id, kind="turn", options=turn_options(state, actor))
    return True


def _advance(state: GameState) -> None:
    state.turn_index += 1
    if state.turn_index >= len(state.turn_order):
        state.turn_index = 0
        state.round += 1


def start_turn(state: GameState, events: list[Event]) -> None:
    for _ in state.turn_order:
        if _begin_turn(state, events):
            return
        events.append(TurnEnded(actor=state.current_actor.id))
        _advance(state)
    state.pending = None


def end_turn(state: GameState, events: list[Event]) -> None:
    events.append(TurnEnded(actor=state.current_actor.id))
    _advance(state)
    start_turn(state, events)
