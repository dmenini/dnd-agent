from pathlib import Path

import pytest
from pydantic import ValidationError

from dnd.content import (
    ConditionDef,
    ContentDB,
    ContentError,
    FeatureDef,
    TriggerDef,
    WeaponDef,
    default_content,
    load_content,
)

CLUB = WeaponDef(id="club", name="Club", category="simple", kind="melee", damage="1d4", damage_type="bludgeoning")
WEAPON_PREFIX = "- id: x\n  name: X\n  category: simple\n  kind: melee\n  damage: 1d4\n"


def test_default_content_loads_slice(content: ContentDB) -> None:
    assert {"aria", "bram"} <= content.characters.keys()
    assert {"wolf", "bandit"} <= content.monsters.keys()
    assert content.encounters["wolf_ambush"].map == "crossroads"
    assert content.encounters["wolf_ambush"].disengage_after_rounds == 3  # default when YAML leaves it out
    assert len(content.version) == 12


def test_default_content_loads_rogue(content: ContentDB) -> None:
    assert content.classes["rogue"].subclass_level == 3
    assert content.characters["kestrel"].class_id == "rogue"
    assert content.monsters["scout"].skills == ["stealth", "perception"]
    encounter = content.encounters["reed_ambush"]
    assert encounter.map == "reeds"
    assert {party.id for party in encounter.parties} == {"heroes", "raiders"}


def test_default_content_has_the_wizard_and_cleric_spells(content: ContentDB) -> None:
    assert set(content.spells) == {
        "fire_bolt",
        "ray_of_frost",
        "shocking_grasp",
        "magic_missile",
        "burning_hands",
        "thunderwave",
        "scorching_ray",
        "shatter",
        "misty_step",
        "sacred_flame",
        "bless",
        "cure_wounds",
        "healing_word",
        "guiding_bolt",
        "shield_of_faith",
        "hold_person",
        "lesser_restoration",
    }


def test_version_changes_with_content(content: ContentDB) -> None:
    changed = content.extend(weapons={"club": CLUB})
    assert changed.version != content.version
    assert "club" not in content.weapons


def test_version_is_stable(content: ContentDB) -> None:
    assert content.extend().version == content.version


@pytest.mark.parametrize(
    ("yaml_text", "message_part"),
    [
        (WEAPON_PREFIX + "  damage_type: wet\n", "weapons.yaml"),
        (WEAPON_PREFIX + "  damage_type: fire\n" + WEAPON_PREFIX + "  damage_type: fire\n", "duplicate id 'x'"),
        (WEAPON_PREFIX + "  damage_type: fire\n  damage: [\n", "weapons.yaml: invalid YAML"),
    ],
)
def test_invalid_files_raise_content_error(tmp_path: Path, yaml_text: str, message_part: str) -> None:
    (tmp_path / "weapons.yaml").write_text(yaml_text)
    with pytest.raises(ContentError, match=message_part):
        load_content(tmp_path)


def test_missing_files_are_empty_collections(tmp_path: Path) -> None:
    (tmp_path / "weapons.yaml").write_text(WEAPON_PREFIX + "  damage_type: fire\n")
    content = load_content(tmp_path)
    assert content.weapons.keys() == {"x"}
    assert content.monsters == {}


@pytest.mark.parametrize(
    ("collection", "entry_id", "field", "value"),
    [("monsters", "wolf", "hp", 1), ("weapons", "longsword", "damage", "1d12"), ("characters", "aria", "level", 5)],
)
def test_default_content_defs_are_frozen(collection: str, entry_id: str, field: str, value: object) -> None:
    entry = getattr(default_content(), collection)[entry_id]
    with pytest.raises(ValidationError, match="frozen"):
        setattr(entry, field, value)


def test_content_db_is_frozen(content: ContentDB) -> None:
    with pytest.raises(ValidationError, match="frozen"):
        content.version = "other"


def test_unknown_condition_in_reckless_attack_is_rejected(content: ContentDB) -> None:
    wolf = content.monsters["wolf"]
    feature = FeatureDef(id="wild", name="Wild", description="Test", reckless_attack="no_such_condition")
    with pytest.raises(ContentError, match="no_such_condition"):
        content.extend(monsters={"wolf": wolf.model_copy(update={"traits": [feature]})})


def test_unknown_condition_in_ends_when_is_rejected(content: ContentDB) -> None:
    condition = ConditionDef(id="odd", name="Odd", description="Test", ends_when=["no_such_condition"])
    with pytest.raises(ContentError, match="no_such_condition"):
        content.extend(conditions={"odd": condition})


def test_unknown_condition_in_a_trigger_is_rejected(content: ContentDB) -> None:
    trigger = TriggerDef.model_validate({"on": "condition_ended", "condition": "no_such_condition", "effects": []})
    condition = ConditionDef(id="odd", name="Odd", description="Test", triggers=[trigger])
    with pytest.raises(ContentError, match="no_such_condition"):
        content.extend(conditions={"odd": condition})


def test_yaml_on_key_is_a_string_not_a_boolean(tmp_path: Path) -> None:
    (tmp_path / "conditions.yaml").write_text(
        "- id: glowing\n  name: Glowing\n  description: Test\n  triggers:\n"
        "    - on: turn_start\n      effects: [{type: heal, amount: 1}]\n"
    )
    (trigger,) = load_content(tmp_path).conditions["glowing"].triggers
    assert trigger.on == "turn_start"
