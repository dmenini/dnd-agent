"""Ability modifiers and the variables available to content expressions."""

from dnd.content.expressions import VARIABLE_NAMES
from dnd.engine.state import Creature


def ability_mod(score: int) -> int:
    return (score - 10) // 2


def proficiency_bonus(level: int) -> int:
    return 2 + (level - 1) // 4


def spell_bonuses(proficiency: int, casting_mod: int | None) -> tuple[int, int]:
    """Return (spell attack bonus, spell save DC); both are 0 without a spellcasting ability."""
    if casting_mod is None:
        return 0, 0
    return proficiency + casting_mod, 8 + proficiency + casting_mod


def variables_for(creature: Creature, spell_level: int = 0) -> dict[str, int]:
    casting_mod = None if creature.spell_ability is None else ability_mod(creature.abilities[creature.spell_ability])
    spell_attack, spell_dc = spell_bonuses(creature.proficiency_bonus, casting_mod)
    values = {
        "level": creature.level,
        "proficiency_bonus": creature.proficiency_bonus,
        "spell_attack": spell_attack,
        "spell_dc": spell_dc,
        "spell_level": spell_level,
        "damage": 0,  # a trigger passes the damage taken or dealt through `extra_variables`
        **{f"{ability}_mod": ability_mod(score) for ability, score in creature.abilities.items()},
    }
    return {name: values[name] for name in VARIABLE_NAMES}
