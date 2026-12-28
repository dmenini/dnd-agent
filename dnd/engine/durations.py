"""When conditions end: exact end points and turn boundaries."""

from collections.abc import Callable

from dnd.content import Boundary, NeverUntil, RoundsUntil, TurnUntil, Until
from dnd.engine.events import ConditionAdded, ConditionRemoved, Event
from dnd.engine.predicates import condition_ids
from dnd.engine.savingthrows import saving_throw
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
                caster=caster.id,
                ends_of=of,
                ends_at=until.boundary,
                ends_round=end_point(state, of, until.boundary),
            )
        case RoundsUntil():
            return ActiveCondition(
                condition=condition,
                source=source,
                caster=caster.id,
                ends_of=caster.id,
                ends_at="start",
                ends_round=state.round + until.rounds,
            )
        case NeverUntil():
            return ActiveCondition(condition=condition, source=source, caster=caster.id)


def add_condition(state: GameState, target: Creature, instance: ActiveCondition, events: list[Event]) -> None:
    """Add an instance. The same source refreshes its instance; another source stacks.

    `ConditionAdded` fires only when the id was not already in effect, also through another condition's `also_apply`.
    """
    for index, existing in enumerate(target.conditions):
        if existing.condition == instance.condition and (existing.caster, existing.source) == (
            instance.caster,
            instance.source,
        ):
            target.conditions[index] = instance
            return
    is_new = instance.condition not in condition_ids(state, target)
    target.conditions.append(instance)
    if is_new:
        events.append(ConditionAdded(target=target.id, condition=instance.condition))


def remove_conditions(
    state: GameState, target: Creature, keep: Callable[[ActiveCondition], bool], events: list[Event]
) -> None:
    """Remove the instances `keep` rejects. `keep` must be pure: it may be called more than once per instance.

    `ConditionRemoved` fires once per id that is no longer in effect, also through another condition's `also_apply`.
    """
    removed = [active for active in target.conditions if not keep(active)]
    if not removed:
        return
    target.conditions = [active for active in target.conditions if keep(active)]
    still_in_effect = set(condition_ids(state, target))
    announced = dict.fromkeys(active.condition for active in removed if active.condition not in still_in_effect)
    events.extend(ConditionRemoved(target=target.id, condition=condition) for condition in announced)


def _remove_instances(
    state: GameState, target: Creature, instances: list[ActiveCondition], events: list[Event]
) -> None:
    """Remove exactly these instances, matched by identity, so an equal twin stays."""
    remove_conditions(state, target, lambda active: not any(active is gone for gone in instances), events)


def turn_boundary(state: GameState, creature: Creature, boundary: Boundary, events: list[Event]) -> None:
    """Run a turn boundary of `creature`: end what is due on any creature, then roll its repeated saves."""
    for holder in state.creatures.values():
        expired = [
            active
            for active in holder.conditions
            if active.ends_of == creature.id
            and active.ends_at == boundary
            and active.ends_round is not None
            and active.ends_round <= state.round
        ]
        _remove_instances(state, holder, expired, events)
    if creature.dead:
        return
    for active in list(creature.conditions):
        if active.save_ability is None or active.save_dc is None or active.save_at != boundary:
            continue
        if saving_throw(state, creature, active.save_ability, active.save_dc, events, purpose="repeat"):
            _remove_instances(state, creature, [active], events)
