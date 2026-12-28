"""The session loop: ask the controller of the pending actor, apply, emit."""

from collections.abc import Awaitable, Callable, Mapping, Sequence

from dnd.agents.base import Controller, Observer
from dnd.engine import ReplayStep, apply, party_events, party_view
from dnd.engine.choices import Choice, IllegalChoice
from dnd.engine.events import Event
from dnd.engine.state import Creature, GameState

Step = ReplayStep

__all__ = ["NoController", "SessionStalled", "Step", "run_session"]


class SessionStalled(RuntimeError):  # noqa: N818
    """Raised when a session makes more choices than allowed."""


class NoController(RuntimeError):  # noqa: N818
    """Raised when an actor takes its turn and neither the controllers nor a factory provide a controller for it."""


def _observers(state: GameState, controllers: Mapping[str, Controller]) -> list[tuple[Observer, str]]:
    """Each distinct observing controller with the party of the first actor it is registered for."""
    found: dict[int, tuple[Observer, str]] = {}
    for creature_id, controller in controllers.items():
        if isinstance(controller, Observer) and id(controller) not in found:
            found[id(controller)] = (controller, state.creatures[creature_id].party)
    return list(found.values())


def _register_new(
    state: GameState,
    controllers: dict[str, Controller],
    observers: list[tuple[Observer, str]],
    controller_for: Callable[[Creature], Controller] | None,
) -> None:
    """Give each creature that has no controller one from the factory; observers join the list for their party.

    Commanded summons never take a turn, so they get none. Without a factory the error comes on the actor's turn.
    """
    if controller_for is None:
        return
    for creature in state.creatures.values():
        if creature.id in controllers or (creature.summon is not None and creature.summon.control == "commanded"):
            continue
        controller = controller_for(creature)
        controllers[creature.id] = controller
        if isinstance(controller, Observer) and all(known is not controller for known, _ in observers):
            observers.append((controller, creature.party))


async def run_session(
    state: GameState,
    controllers: Mapping[str, Controller],
    emit: Callable[[Step], Awaitable[None]],
    *,
    initial_events: Sequence[Event] = (),
    debug_view: bool = False,
    max_choices: int = 10_000,
    on_illegal: Callable[[str, Choice, IllegalChoice], Awaitable[None]] | None = None,
    controller_for: Callable[[Creature], Controller] | None = None,
) -> GameState:
    """Drive `state` to its end. `controller_for` makes the controller of a creature that appears mid-game."""
    controllers = dict(controllers)
    if initial_events:
        await emit(Step(state, state, list(initial_events)))
    observers = _observers(state, controllers)
    _register_new(state, controllers, observers, controller_for)
    for observer, party in observers:
        observer.observe(
            party_view(state, party, debug=debug_view),
            party_events(state, state, party, initial_events, debug=debug_view),
        )
    made = 0
    while state.outcome is None and state.pending is not None:
        if made >= max_choices:
            msg = f"session made more than {max_choices} choices without finishing"
            raise SessionStalled(msg)
        pending = state.pending
        actor = state.creatures[pending.actor]
        view = party_view(state, actor.party, debug=debug_view)
        if actor.id not in controllers:
            msg = f"no controller for {actor.id}, and no controller_for factory to make one"
            raise NoController(msg)
        choice = await controllers[actor.id].choose(view, pending)
        try:
            after, events = apply(state, choice)
        except IllegalChoice as error:
            if on_illegal is None:
                raise
            made += 1
            await on_illegal(actor.id, choice, error)
            continue
        before, state = state, after
        made += 1
        await emit(Step(before, state, events))
        _register_new(state, controllers, observers, controller_for)
        for observer, party in observers:
            observer.observe(
                party_view(state, party, debug=debug_view),
                party_events(before, state, party, events, debug=debug_view),
            )
    return state
