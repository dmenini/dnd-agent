"""The single trigger pipeline: content triggers fire at engine hook points through `fire`."""

from collections.abc import Sequence

from pydantic import BaseModel, ConfigDict

from dnd.content import Hook, TriggerDef
from dnd.engine import combat  # combat fires hooks through this module: both use module attributes, never names
from dnd.engine.dice import RollMode
from dnd.engine.events import Event
from dnd.engine.predicates import RollOutcome, condition_ids, evaluate_predicate
from dnd.engine.profiles import AttackProfile
from dnd.engine.state import Creature, GameState

_UNCONSCIOUS_HOOKS: tuple[Hook, ...] = ("took_damage", "condition_ended")


class HookContext(BaseModel):
    """What a hook knows: the attack, the damage amount, and the condition that ended."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    attack: AttackProfile | None = None
    damage: int = 0
    condition: str | None = None
    mode: RollMode | None = None
    hit: bool = False
    crit: bool = False


def _triggers_of(state: GameState, creature: Creature) -> list[tuple[str, TriggerDef]]:
    triggers = [(sourced.source, sourced.trigger) for sourced in creature.triggers]
    for condition_id in condition_ids(state, creature):
        definition = state.conditions.get(condition_id)
        if definition is not None:
            triggers.extend((condition_id, trigger) for trigger in definition.triggers)
    return triggers


def fire(
    state: GameState,
    hook: Hook,
    owner: Creature,
    other: Creature | None,
    context: HookContext,
    events: list[Event],
    *,
    extra_triggers: Sequence[tuple[str, TriggerDef]] = (),
) -> None:
    """Apply the effects of each of the owner's triggers on `hook` whose filters match, in source order.

    Dead owners fire nothing. Owners that are not conscious fire only `took_damage` and `condition_ended`.
    The triggers are collected once, so a trigger can remove its own condition. The owner's state is checked
    before each trigger, so an owner that an earlier trigger drops fires no more.
    `extra_triggers` come after the owner's own: the triggers of conditions that just ended.
    """
    outcome = None if context.mode is None else RollOutcome(mode=context.mode, hit=context.hit, crit=context.crit)
    for source, trigger in [*_triggers_of(state, owner), *extra_triggers]:
        if owner.dead or (not owner.is_conscious and hook not in _UNCONSCIOUS_HOOKS):
            return
        if trigger.on != hook:
            continue
        if trigger.condition is not None and trigger.condition != context.condition:
            continue
        if trigger.when is not None and not evaluate_predicate(
            state, trigger.when, owner, other, context.attack, outcome=outcome
        ):
            continue
        target = owner if trigger.target == "self" else other
        if target is None:
            continue
        combat.apply_effects(
            state,
            owner,
            target,
            trigger.effects,
            source,
            events,
            extra_variables={"damage": context.damage},
            from_trigger=True,
            crit=context.crit,
            attack=context.attack,
        )
