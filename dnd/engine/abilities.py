"""Ability modifiers and the variables available to content expressions."""

from dnd.content.expressions import VARIABLE_NAMES
from dnd.engine.state import Creature


def ability_mod(score: int) -> int:
    return (score - 10) // 2


def proficiency_bonus(level: int) -> int:
    return 2 + (level - 1) // 4


def variables_for(creature: Creature) -> dict[str, int]:
    values = {
        "level": creature.level,
        "proficiency_bonus": creature.proficiency_bonus,
        "spell_attack": 0,
        "spell_dc": 0,
        "spell_level": 0,
        **{f"{ability}_mod": ability_mod(score) for ability, score in creature.abilities.items()},
    }
    return {name: values[name] for name in VARIABLE_NAMES}
