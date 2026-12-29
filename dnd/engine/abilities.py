"""Ability modifiers and the variables available to content expressions."""

from collections.abc import Mapping

from dnd.content.expressions import VARIABLE_NAMES
from dnd.content.schema.common import Ability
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


def expression_variables(
    abilities: Mapping[Ability, int],
    level: int,
    proficiency: int,
    spell_ability: Ability | None = None,
    spell_level: int = 0,
) -> dict[str, int]:
    """The variables content expressions may use, for a creature with these stats."""
    casting_mod = None if spell_ability is None else ability_mod(abilities[spell_ability])
    spell_attack, spell_dc = spell_bonuses(proficiency, casting_mod)
    values = {
        "level": level,
        "proficiency_bonus": proficiency,
        "spell_attack": spell_attack,
        "spell_dc": spell_dc,
        "spell_level": spell_level,
        "damage": 0,  # a trigger passes the damage taken or dealt through `extra_variables`
        **{f"{ability}_mod": ability_mod(score) for ability, score in abilities.items()},
    }
    return {name: values[name] for name in VARIABLE_NAMES}


def variables_for(creature: Creature, spell_level: int = 0) -> dict[str, int]:
    return expression_variables(
        creature.abilities, creature.level, creature.proficiency_bonus, creature.spell_ability, spell_level
    )
