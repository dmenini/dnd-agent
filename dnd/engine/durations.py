"""When conditions end: exact end points and turn boundaries."""

from collections.abc import Callable

from dnd.content import Boundary, NeverUntil, RoundsUntil, TurnUntil, Until
from dnd.engine.events import (
    ConcentrationEnded,
    ConcentrationReason,
    ConditionAdded,
    ConditionRemoved,
    Event,
    SummonEndReason,
)
from dnd.engine.predicates import condition_ids, is_incapacitated
from dnd.engine.savingthrows import saving_throw
from dnd.engine.state import ActiveCondition, ConditionEndPoint, Creature, GameState

SUMMONED = "summoned"


def end_point(state: GameState, of: str) -> int:
    """The round of the next turn boundary of creature `of`: this round if `of` acts later in it, else the next.

    Start and end of a turn fall in the same round, so the boundary does not matter.
    """
    if state.turn_order.index(of) > state.turn_index:
        return state.round
    return state.round + 1


def _clock_of(state: GameState, creature: Creature) -> str:
    """The creature whose turns count for `creature`: itself, or its owner when it has no slot (commanded summon)."""
    if creature.id not in state.turn_order and creature.summon is not None:
        return creature.summon.owner
    return creature.id


def instance_for(
    state: GameState, until: Until, *, condition: str, source: str, caster: Creature, target: Creature
) -> ActiveCondition:
    """Build the condition instance with its end point filled in from `until`."""
    match until:
        case TurnUntil():
            of = _clock_of(state, caster if until.of == "caster" else target)
            return ActiveCondition(
                condition=condition,
                source=source,
                caster=caster.id,
                end=ConditionEndPoint(of=of, at=until.boundary, round=end_point(state, of)),
            )
        case RoundsUntil():
            return ActiveCondition(
                condition=condition,
                source=source,
                caster=caster.id,
                end=ConditionEndPoint(of=_clock_of(state, caster), at="start", round=state.round + until.rounds),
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
    _end_on_gain(state, target, events)
    if target.concentration is not None and is_incapacitated(state, target):
        end_concentration(state, target, "incapacitated", events)


def _end_on_gain(state: GameState, target: Creature, events: list[Event]) -> None:
    """Remove the instances whose condition lists an id the bearer now has in `ends_when`."""
    gained = set(condition_ids(state, target))

    def ends(active: ActiveCondition) -> bool:
        definition = state.conditions.get(active.condition)
        return definition is not None and any(listed in gained for listed in definition.ends_when)

    if any(ends(active) for active in target.conditions):
        remove_conditions(state, target, lambda active: not ends(active), events)


def has_linked_instance(state: GameState, caster: Creature) -> bool:
    """Whether any creature bears an instance that depends on the concentration of `caster`."""
    return any(
        active.caster == caster.id and active.concentration
        for holder in state.creatures.values()
        for active in holder.conditions
    )


def end_concentration(state: GameState, caster: Creature, reason: ConcentrationReason, events: list[Event]) -> None:
    """End the concentration of `caster`, if any, and remove every instance linked to it."""
    if caster.concentration is None:
        return
    spell = caster.concentration.spell
    caster.concentration = None
    events.append(ConcentrationEnded(actor=caster.id, spell=spell, reason=reason))
    for holder in state.creatures.values():
        remove_conditions(
            state, holder, lambda active: not (active.caster == caster.id and active.concentration), events
        )


def remove_conditions(
    state: GameState,
    target: Creature,
    keep: Callable[[ActiveCondition], bool],
    events: list[Event],
    *,
    reason: ConcentrationReason = "no_targets",
) -> None:
    """Remove the instances `keep` rejects.

    `ConditionRemoved` fires once per id that is no longer in effect, also through another condition's `also_apply`.
    Then the `condition_ended` hook fires once per such id, also with the triggers of the ended conditions.
    A caster whose last linked instance goes loses concentration, for `reason`.
    """
    kept: list[ActiveCondition] = []
    removed: list[ActiveCondition] = []
    for active in target.conditions:
        (kept if keep(active) else removed).append(active)
    if not removed:
        return
    target.conditions = kept
    still_in_effect = set(condition_ids(state, target))
    announced = dict.fromkeys(active.condition for active in removed if active.condition not in still_in_effect)
    events.extend(ConditionRemoved(target=target.id, condition=condition) for condition in announced)
    # A module-level import would be circular: triggers imports combat, which imports this module.
    from dnd.engine.summons import vanish  # noqa: PLC0415
    from dnd.engine.triggers import HookContext, fire  # noqa: PLC0415

    ended_triggers = [
        (condition, trigger)
        for condition in announced
        if (definition := state.conditions.get(condition)) is not None
        for trigger in definition.triggers
    ]
    for condition in announced:
        fire(
            state,
            "condition_ended",
            target,
            None,
            HookContext(condition=condition),
            events,
            extra_triggers=ended_triggers,
        )
    for active in removed:
        if active.condition == SUMMONED and target.summon is not None:
            vanish(state, target, _vanish_reason(target, active, reason), events)
    for caster_id in dict.fromkeys(active.caster for active in removed if active.concentration and active.caster):
        caster = state.creatures[caster_id]
        if not has_linked_instance(state, caster):
            end_concentration(state, caster, reason, events)


def _vanish_reason(summon: Creature, marker: ActiveCondition, reason: ConcentrationReason) -> SummonEndReason:
    if summon.dead:
        return "killed"
    if reason == "expired":
        return "expired"
    return "concentration" if marker.concentration else "dismissed"


def end_linked_on_death(state: GameState, creature: Creature, events: list[Event]) -> None:
    """A dead creature keeps no concentration-linked instance, so a caster loses a spell with no target left.

    A dead summon also loses its marker, whatever the marker's kind, and so vanishes.
    """
    remove_conditions(
        state,
        creature,
        lambda active: not (active.concentration or (creature.summon is not None and active.condition == SUMMONED)),
        events,
    )


def _remove_instances(
    state: GameState,
    target: Creature,
    instances: list[ActiveCondition],
    events: list[Event],
    *,
    reason: ConcentrationReason = "no_targets",
) -> None:
    """Remove exactly these instances, matched by identity, so an equal twin stays."""
    remove_conditions(
        state, target, lambda active: not any(active is gone for gone in instances), events, reason=reason
    )


def turn_boundary(state: GameState, creature: Creature, boundary: Boundary, events: list[Event]) -> None:
    """Run a turn boundary of `creature`: end what is due on any creature, then roll its repeated saves."""
    for holder in state.creatures.values():
        expired = [
            active
            for active in holder.conditions
            if active.end is not None
            and active.end.of == creature.id
            and active.end.at == boundary
            and active.end.round <= state.round
        ]
        if expired:
            _remove_instances(state, holder, expired, events, reason="expired")
    if creature.dead:
        return
    for active in list(creature.conditions):
        if not any(active is present for present in creature.conditions):
            continue  # an earlier save in this loop already removed it
        save = active.repeat_save
        if save is None or save.at != boundary:
            continue
        if saving_throw(state, creature, save.ability, save.dc, events, purpose="repeat"):
            _remove_instances(state, creature, [active], events)
