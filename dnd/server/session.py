"""The session loop: ask the controller of the pending actor, apply, emit."""

from collections.abc import Awaitable, Callable, Mapping

from dnd.agents.base import Controller
from dnd.engine import apply, party_view
from dnd.engine.events import Event
from dnd.engine.state import GameState


class SessionStalled(RuntimeError):  # noqa: N818
    """Raised when a session makes more choices than allowed."""


async def run_session(
    state: GameState,
    controllers: Mapping[str, Controller],
    emit: Callable[[list[Event]], Awaitable[None]],
    *,
    debug_view: bool = False,
    max_choices: int = 10_000,
) -> GameState:
    made = 0
    while state.outcome is None and state.pending is not None:
        if made >= max_choices:
            msg = f"session made more than {max_choices} choices without finishing"
            raise SessionStalled(msg)
        pending = state.pending
        actor = state.creatures[pending.actor]
        view = party_view(state, actor.party, debug=debug_view)
        choice = await controllers[actor.id].choose(view, pending)
        state, events = apply(state, choice)
        made += 1
        await emit(events)
    return state
