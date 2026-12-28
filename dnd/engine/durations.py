"""When conditions end: exact end points and turn boundaries."""

from dnd.content import Boundary, NeverUntil, RoundsUntil, TurnUntil, Until
from dnd.engine.events import ConditionRemoved, Event
from dnd.engine.state import ActiveCondition, Creature, GameState


def end_point(state: GameState, of: str, boundary: Boundary) -> int:  # noqa: ARG001 - same round either way
    """The round of the next `boundary` of creature `of`: this round if `of` acts later in it, else the next."""
    if state.turn_order.index(of) > state.turn_index:
        return state.round
    return state.round + 1


def instance_for(
    state: GameState, until: Until, *, condition: str, source: str, caster: Creature, target: Creature
) -> ActiveCondition:
    """Build the condition instance with its end point filled in from `until`."""
    match until:
        case TurnUntil():
            of = caster.id if until.of == "caster" else target.id
            return ActiveCondition(
                condition=condition,
                source=source,
                ends_of=of,
                ends_at=until.boundary,
                ends_round=end_point(state, of, until.boundary),
            )
        case RoundsUntil():
            return ActiveCondition(
                condition=condition,
                source=source,
                ends_of=caster.id,
                ends_at="start",
                ends_round=state.round + until.rounds,
            )
        case NeverUntil():
            return ActiveCondition(condition=condition, source=source)


def turn_boundary(state: GameState, creature: Creature, boundary: Boundary, events: list[Event]) -> None:
    """Remove every instance, on any creature, that ends at this boundary of `creature`."""
    for holder in state.creatures.values():
        expired = [
            active
            for active in holder.conditions
            if active.ends_of == creature.id
            and active.ends_at == boundary
            and active.ends_round is not None
            and active.ends_round <= state.round
        ]
        if not expired:
            continue
        holder.conditions = [active for active in holder.conditions if active not in expired]
        events.extend(ConditionRemoved(target=holder.id, condition=active.condition) for active in expired)
