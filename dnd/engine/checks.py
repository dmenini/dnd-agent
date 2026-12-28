"""Ability and skill checks."""

from dnd.content import SKILL_ABILITY, Ability, Skill
from dnd.engine.abilities import ability_mod
from dnd.engine.events import AbilityCheckRolled, Contribution, Event
from dnd.engine.modifiers import Query, query
from dnd.engine.state import Creature, GameState

PASSIVE_BASE = 10
PASSIVE_MODE_BONUS = 5


def _base_parts(creature: Creature, ability: Ability, skill: Skill | None) -> list[Contribution]:
    parts = [Contribution(source=f"{ability}_mod", kind="add", value=ability_mod(creature.abilities[ability]))]
    if skill is not None and skill in creature.skills:
        multiplier = 2 if skill in creature.expertise else 1
        parts.append(Contribution(source="proficiency", kind="add", value=multiplier * creature.proficiency_bonus))
    return parts


def roll_check(
    state: GameState,
    actor: str,
    *,
    ability: Ability,
    skill: Skill | None = None,
    dc: int | None = None,
    events: list[Event],
) -> int:
    """Roll an ability check of `actor`, report it, and return the total."""
    creature = state.creatures[actor]
    parts = _base_parts(creature, ability, skill)
    result = query(state, Query(kind="ability_check", actor=actor, ability=ability, skill=skill))
    d20 = state.dice.d20(result.mode)
    total = d20.kept + sum(part.value or 0 for part in parts) + result.add
    events.append(
        AbilityCheckRolled(
            actor=actor,
            ability=ability,
            skill=skill,
            d20=d20,
            contributions=[*parts, *result.contributions],
            total=total,
            dc=dc,
            success=None if dc is None else total >= dc,
        )
    )
    return total


def passive_score(state: GameState, actor: str, skill: Skill) -> int:
    """10 + the check modifiers, +5 for advantage and -5 for disadvantage. Rolls no dice."""
    creature = state.creatures[actor]
    ability = SKILL_ABILITY[skill]
    parts = _base_parts(creature, ability, skill)
    result = query(state, Query(kind="ability_check", actor=actor, ability=ability, skill=skill, modes_only=True))
    mode_bonus = {"advantage": PASSIVE_MODE_BONUS, "disadvantage": -PASSIVE_MODE_BONUS, "normal": 0}[result.mode]
    return PASSIVE_BASE + sum(part.value or 0 for part in parts) + mode_bonus
