"""Hiding: the `hidden` condition, the Stealth roll and the found-check."""

from dnd.engine.checks import passive_score, roll_check
from dnd.engine.durations import add_condition, remove_conditions
from dnd.engine.events import Event
from dnd.engine.geometry import line_of_sight
from dnd.engine.predicates import is_incapacitated
from dnd.engine.state import ActiveCondition, Creature, GameState

HIDDEN = "hidden"


def is_hidden(creature: Creature) -> bool:
    return creature.is_conscious and any(active.condition == HIDDEN for active in creature.conditions)


def _watchers(state: GameState, creature: Creature) -> list[Creature]:
    """Conscious, non-incapacitated enemies with a line of sight to `creature`."""
    return [
        enemy
        for enemy in state.creatures.values()
        if enemy.party != creature.party
        and enemy.is_conscious
        and not is_incapacitated(state, enemy)
        and line_of_sight(state.grid, enemy.position, creature.position)
    ]


def can_hide(state: GameState, actor: Creature) -> bool:
    if is_hidden(actor):
        return False
    return state.grid.is_concealed(actor.position) or not _watchers(state, actor)


def hide(state: GameState, actor: Creature, events: list[Event]) -> None:
    """Roll Stealth once and keep the total as the DC to find the actor."""
    total = roll_check(state, actor.id, ability="dex", skill="stealth", events=events)
    add_condition(state, actor, ActiveCondition(condition=HIDDEN, source=actor.id, stealth_dc=total), events)


def reveal(state: GameState, creature: Creature, events: list[Event]) -> None:
    if any(active.condition == HIDDEN for active in creature.conditions):
        remove_conditions(state, creature, lambda active: active.condition != HIDDEN, events)


def find_hidden(state: GameState, events: list[Event]) -> None:
    """Reveal each hidden creature that an enemy in sight notices with its passive Perception."""
    for creature in list(state.creatures.values()):
        if not is_hidden(creature):
            continue
        stealth_dc = next(active.stealth_dc for active in creature.conditions if active.condition == HIDDEN)
        dc = 0 if stealth_dc is None else stealth_dc  # a hider with no roll on record is found by any watcher
        if any(passive_score(state, enemy.id, "perception") >= dc for enemy in _watchers(state, creature)):
            reveal(state, creature, events)
