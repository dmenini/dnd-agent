"""Saving throws."""

from dnd.content import Ability
from dnd.engine.abilities import ability_mod
from dnd.engine.events import Contribution, Event, SavePurpose, SavingThrowRolled
from dnd.engine.modifiers import Query, query
from dnd.engine.state import Creature, GameState


def saving_throw(
    state: GameState,
    creature: Creature,
    ability: Ability,
    dc: int,
    events: list[Event],
    *,
    purpose: SavePurpose,
    source: Creature | None = None,
) -> bool:
    """Roll a saving throw of `creature`, report it with its `purpose`, and return whether it succeeded."""
    parts = [Contribution(source=f"{ability}_mod", kind="add", value=ability_mod(creature.abilities[ability]))]
    if ability in creature.saves:
        parts.append(Contribution(source="proficiency", kind="add", value=creature.proficiency_bonus))
    result = query(
        state, Query(kind="saving_throw", actor=creature.id, ability=ability, source=source.id if source else None)
    )
    d20 = state.dice.d20(result.mode)
    total = d20.kept + sum(part.value or 0 for part in parts) + result.add
    success = not result.auto_fail and total >= dc
    events.append(
        SavingThrowRolled(
            actor=creature.id,
            ability=ability,
            dc=dc,
            d20=d20,
            contributions=[*parts, *result.contributions],
            total=total,
            success=success,
            purpose=purpose,
        )
    )
    return success
