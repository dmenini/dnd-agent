import json
from pathlib import Path
from typing import Any

import pytest
import yaml

from dnd.content.schema.creatures import MonsterDef
from scripts.import_srd_monsters import Unsupported, convert_monster, main, parse_attack

PIERCING: dict[str, Any] = {"damage_type": {"index": "piercing"}, "damage_dice": "1d6+2"}
BITE: dict[str, Any] = {
    "name": "Bite",
    "desc": "Melee Attack Roll: +4, reach 5 ft. Hit: 5 (1d6 + 2) Piercing damage.",
    "damage": [PIERCING],
    "attack_bonus": 4,
}
BOW = {
    "name": "Longbow",
    "desc": "Ranged Attack Roll: +4, range 150/600 ft. Hit: 7 (1d8 + 2) Piercing damage.",
    "damage": [{"damage_type": {"index": "piercing"}, "damage_dice": "1d8+2"}],
    "attack_bonus": 4,
}
EITHER = {
    **BITE,
    "name": "Javelin",
    "desc": "Melee or Ranged Attack Roll: +6, reach 5 ft. or range 30/120 ft. Hit: 11 (2d6 + 4) Piercing damage.",
}
SAVE_ACTION = {"name": "Web", "desc": "Dexterity Saving Throw: DC 13, one creature. Failure: Restrained."}
RIDER = {**BITE, "desc": BITE["desc"] + " If the target is Medium or smaller, it has the Prone condition."}
TWO_DAMAGES = {**BITE, "damage": [PIERCING, PIERCING], "desc": BITE["desc"] + " plus 7 (2d6) Poison damage."}


def _raw(*actions: dict[str, Any], **fields: object) -> dict[str, Any]:
    raw = {
        "index": "test-beast", "name": "Test Beast", "type": "beast", "armor_class": [{"value": 12}], "hit_points": 11,
        "speed": {"walk": "40 ft."}, "strength": 14, "dexterity": 15, "constitution": 12, "intelligence": 3,
        "wisdom": 12, "charisma": 6, "damage_resistances": [], "damage_vulnerabilities": [], "damage_immunities": [],
        "special_abilities": [], "actions": list(actions), "proficiency_bonus": 2,
        "proficiencies": [
            {"value": 5, "proficiency": {"index": "skill-perception"}},
            {"value": 3, "proficiency": {"index": "saving-throw-dex"}},
        ],
    }  # fmt: skip
    return raw | fields


def test_melee_attack_parses() -> None:
    assert parse_attack(BITE) == {
        "id": "bite", "name": "Bite", "kind": "melee", "to_hit": 4, "reach_ft": 5, "damage": "1d6+2",
        "damage_type": "piercing",
    }  # fmt: skip


def test_ranged_attack_has_ranges() -> None:
    parsed = parse_attack(BOW)
    assert parsed is not None
    assert (parsed["kind"], parsed["normal_range_ft"], parsed["long_range_ft"]) == ("ranged", 150, 600)


def test_melee_or_ranged_becomes_melee() -> None:
    parsed = parse_attack(EITHER)
    assert parsed is not None
    assert (parsed["kind"], parsed["reach_ft"]) == ("melee", 5)


def test_save_action_is_not_an_attack() -> None:
    assert parse_attack(SAVE_ACTION) is None


@pytest.mark.parametrize("action", [RIDER, TWO_DAMAGES])
def test_riders_and_extra_damage_need_a_hand_edit(action: dict[str, Any]) -> None:
    with pytest.raises(Unsupported):
        parse_attack(action)


def test_convert_produces_a_valid_monster() -> None:
    converted = convert_monster(_raw(BITE))
    MonsterDef.model_validate(converted)
    assert converted["speed_ft"] == 40
    assert converted["skills"] == ["perception"]
    assert converted["saves"] == ["dex"]
    assert "attacks_per_action" not in converted


@pytest.mark.parametrize(
    ("text", "swings"),
    [
        ("The owlbear makes two Rend attacks.", 2),
        ("The ogre makes three attacks, using Bite or Claw in any combination.", 3),
    ],
)
def test_multiattack_sets_attacks_per_action(text: str, swings: int) -> None:
    converted = convert_monster(_raw({"name": "Multiattack", "desc": text}, BITE))
    assert converted["attacks_per_action"] == swings


@pytest.mark.parametrize(
    "raw",
    [
        _raw(BITE, special_abilities=[{"name": "Spider Climb", "desc": "x"}]),
        _raw(BITE, bonus_actions=[{"name": "Shape-Shift", "desc": "x"}]),
        _raw(BITE, SAVE_ACTION),
        _raw({"name": "Multiattack", "desc": "The aboleth makes two Tentacle attacks and uses Dominate Mind."}, BITE),
        _raw(BITE, type="swarm of tiny beasts"),
        _raw(BITE, damage_resistances=["damage type chosen for the draconic origin trait below"]),
    ],
)
def test_unsupported_monsters_are_refused_with_a_reason(raw: dict[str, Any]) -> None:
    with pytest.raises(Unsupported):
        convert_monster(raw)


def test_main_skips_known_ids_and_reports(tmp_path: Path) -> None:
    source = tmp_path / "monsters.json"
    source.write_text(json.dumps([_raw(BITE), _raw(BITE, index="other", name="Other"), _raw(SAVE_ACTION, index="web")]))
    text, skipped = main(source, ["test-beast", "other", "web"], skip_ids={"other"})
    assert [monster["id"] for monster in yaml.safe_load(text)] == ["test_beast"]
    assert {skipped_id for skipped_id, _ in skipped} == {"other", "web"}


@pytest.mark.parametrize(
    ("text", "swings"),
    [
        ("The bear makes one Bite attack and one Claw attack.", 2),
        ("The scorpion makes two Claw attacks and one Sting attack.", 3),
        ("The wyvern makes one Bite attack and one Sting attack.", 2),
    ],
)
def test_multiattack_sums_mixed_clauses(text: str, swings: int) -> None:
    assert convert_monster(_raw({"name": "Multiattack", "desc": text}, BITE))["attacks_per_action"] == swings


@pytest.mark.parametrize("key", ["reactions", "legendary_actions"])
def test_monsters_with_other_action_kinds_are_refused(key: str) -> None:
    with pytest.raises(Unsupported):
        convert_monster(_raw(BITE, **{key: [{"name": "Shape-Shift", "desc": "x"}]}))


def test_pack_tactics_becomes_the_shared_rule() -> None:
    converted = convert_monster(_raw(BITE, special_abilities=[{"name": "Pack Tactics", "desc": "x"}]))
    MonsterDef.model_validate(converted)
    (trait,) = converted["traits"]
    assert trait["id"] == "pack_tactics"
    assert trait["rules"] == [
        {"affects": "attack_roll", "advantage": True, "when": {"type": "ally_adjacent_to_target"}}
    ]


def test_nimble_escape_grants_bonus_disengage_and_hide() -> None:
    converted = convert_monster(_raw(BITE, bonus_actions=[{"name": "Nimble Escape", "desc": "x"}]))
    MonsterDef.model_validate(converted)
    (trait,) = converted["traits"]
    assert (trait["id"], trait["bonus_actions"]) == ("nimble_escape", ["disengage", "hide"])


def test_monsters_without_traits_have_no_traits_key() -> None:
    assert "traits" not in convert_monster(_raw(BITE))


def test_converted_monsters_do_not_share_trait_objects() -> None:
    pack = [{"name": "Pack Tactics", "desc": "x"}]
    first = convert_monster(_raw(BITE, special_abilities=pack))
    second = convert_monster(_raw(BITE, special_abilities=pack))
    assert first["traits"][0] is not second["traits"][0]
    assert "&id" not in yaml.safe_dump([first, second])
