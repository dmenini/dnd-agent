"""Turn flow."""

from dnd.engine.choices import PendingChoice, SimpleOption
from dnd.engine.events import Event, TurnStarted
from dnd.engine.state import GameState


def start_turn(state: GameState, events: list[Event]) -> None:
    actor = state.current_actor
    events.append(TurnStarted(actor=actor.id, round=state.round))
    state.pending = PendingChoice(
        actor=actor.id,
        kind="turn",
        options=[SimpleOption(type="end_turn", label="End turn")],
    )
