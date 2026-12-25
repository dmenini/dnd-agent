"""Derived statistics: armor class, speed and critical threshold."""

from dnd.engine.abilities import ability_mod, proficiency_bonus, variables_for
from dnd.engine.events import Contribution
from dnd.engine.modifiers import Query, query
from dnd.engine.state import Creature, GameState

__all__ = ["ability_mod", "armor_class", "crit_threshold", "proficiency_bonus", "speed_ft", "variables_for"]

_SHIELD_BONUS = 2
_BASE_CRIT_THRESHOLD = 20


def armor_class(state: GameState, creature: Creature) -> tuple[int, list[Contribution]]:
    if creature.kind == "monster":
        base = [Contribution(source="natural", kind="add", value=creature.base_ac or 10)]
    else:
        dex_mod = ability_mod(creature.abilities["dex"])
        if creature.armor is None:
            base = [Contribution(source="unarmored", kind="add", value=10)]
        else:
            if creature.armor.category == "heavy":
                dex_mod = 0
            elif creature.armor.dex_cap is not None:
                dex_mod = min(dex_mod, creature.armor.dex_cap)
            base = [Contribution(source=creature.armor.id, kind="add", value=creature.armor.base_ac)]
        base.append(Contribution(source="dex_mod", kind="add", value=dex_mod))
        if creature.shield is not None:
            base.append(Contribution(source="shield", kind="add", value=_SHIELD_BONUS))
    result = query(state, Query(kind="armor_class", actor=creature.id))
    contributions = [*base, *result.contributions]
    total = sum(item.value or 0 for item in base) + result.add
    if result.set_value is not None:
        total = result.set_value
    return total, contributions


def speed_ft(state: GameState, creature: Creature) -> int:
    result = query(state, Query(kind="speed", actor=creature.id))
    if result.set_value is not None:
        return result.set_value
    return creature.speed_ft + result.add


def crit_threshold(state: GameState, creature: Creature) -> int:
    result = query(state, Query(kind="crit_threshold", actor=creature.id))
    thresholds = [item.value for item in result.contributions if item.kind == "set" and item.value is not None]
    return min([_BASE_CRIT_THRESHOLD, *thresholds])
