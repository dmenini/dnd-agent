"""Attack profiles: what a creature can attack with, and how well."""

from typing import Literal

from pydantic import BaseModel, ConfigDict

from dnd.content import Ability, AttackKind, DamageType, Effect, Rule, WeaponDef
from dnd.engine.abilities import ability_mod
from dnd.engine.events import Contribution
from dnd.engine.state import Creature

_DEFAULT_REACH_FT = 5
_LONG_REACH_FT = 10


class AttackProfile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    name: str
    kind: AttackKind
    to_hit: int
    to_hit_parts: list[Contribution]
    reach_ft: int
    normal_range_ft: int | None
    long_range_ft: int | None
    damage: str
    damage_parts: list[Contribution]
    damage_type: DamageType
    on_hit: list[Effect]
    weapon: WeaponDef | None
    ability: Ability | None = None
    source: Literal["weapon", "spell"] = "weapon"
    rules: list[Rule] = []


def attack_profiles(creature: Creature) -> list[AttackProfile]:
    if creature.kind == "monster":
        return [
            AttackProfile(
                id=attack.id,
                name=attack.name,
                kind=attack.kind,
                to_hit=attack.to_hit,
                to_hit_parts=[Contribution(source="stat_block", kind="add", value=attack.to_hit)],
                reach_ft=attack.reach_ft,
                normal_range_ft=attack.normal_range_ft,
                long_range_ft=attack.long_range_ft,
                damage=str(attack.damage),
                damage_parts=[],
                damage_type=attack.damage_type,
                on_hit=attack.on_hit,
                weapon=None,
            )
            for attack in creature.attacks
        ]
    return [_weapon_profile(creature, weapon) for weapon in creature.weapons]


def _weapon_profile(creature: Creature, weapon: WeaponDef) -> AttackProfile:
    ability = _attack_ability(creature, weapon)
    modifier = ability_mod(creature.abilities[ability])
    parts = [Contribution(source=f"{ability}_mod", kind="add", value=modifier)]
    if weapon.category in creature.weapon_proficiencies or weapon.id in creature.weapon_proficiencies:
        parts.append(Contribution(source="proficiency", kind="add", value=creature.proficiency_bonus))
    two_handed_grip = weapon.versatile_damage is not None and creature.shield is None and len(creature.weapons) == 1
    dice = weapon.versatile_damage if two_handed_grip and weapon.versatile_damage else weapon.damage
    sign = "+" if modifier >= 0 else "-"
    return AttackProfile(
        id=weapon.id,
        name=weapon.name,
        kind=weapon.kind,
        to_hit=sum(part.value or 0 for part in parts),
        to_hit_parts=parts,
        reach_ft=_LONG_REACH_FT if "reach" in weapon.properties else _DEFAULT_REACH_FT,
        normal_range_ft=weapon.normal_range_ft,
        long_range_ft=weapon.long_range_ft,
        damage=f"{dice} {sign} {abs(modifier)}",
        damage_parts=[Contribution(source=f"{ability}_mod", kind="add", value=modifier)],
        damage_type=weapon.damage_type,
        on_hit=[],
        weapon=weapon,
        ability=ability,
    )


def _attack_ability(creature: Creature, weapon: WeaponDef) -> Ability:
    if "finesse" in weapon.properties:
        return "str" if creature.abilities["str"] >= creature.abilities["dex"] else "dex"
    return "str" if weapon.kind == "melee" else "dex"
