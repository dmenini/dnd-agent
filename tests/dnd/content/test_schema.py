import re

import pytest
from pydantic import ValidationError

from dnd.content import (
    AttackDef,
    ContentDB,
    ContentError,
    EncounterDef,
    MapDef,
    MemberDef,
    MonsterDef,
    PartyDef,
    WeaponDef,
)
from dnd.content.schema.effects import HealEffect
from dnd.content.schema.rules import Rule


def test_unknown_references_are_reported_with_paths(content: ContentDB) -> None:
    aria = content.characters["aria"].model_copy(update={"weapons": ["laser"], "armor": "plate"})
    with pytest.raises(ContentError) as error:
        content.extend(characters={"aria": aria})
    assert "characters.aria: weapons.0: unknown weapon 'laser'" in str(error.value)
    assert "characters.aria: armor: unknown armor 'plate'" in str(error.value)


@pytest.mark.parametrize(
    ("choices", "message_part"),
    [
        ({"fighting_style": "kung_fu"}, "unknown option 'kung_fu'"),
        ({"second_wind": "x"}, "unknown feature 'second_wind'"),
    ],
)
def test_invalid_choices_are_rejected(content: ContentDB, choices: dict[str, str], message_part: str) -> None:
    aria = content.characters["aria"].model_copy(update={"choices": choices})
    with pytest.raises(ContentError, match=re.escape(message_part)):
        content.extend(characters={"aria": aria})


def _encounter_with(content: ContentDB, members: list[MemberDef]) -> ContentDB:
    encounter = EncounterDef(
        id="test",
        map="crossroads",
        parties=[PartyDef(id="a", name="A", members=members), PartyDef(id="b", name="B", members=[])],
    )
    return content.extend(encounters={"test": encounter})


@pytest.mark.parametrize(
    ("members", "message_part"),
    [
        ([MemberDef(id="m", kind="monster", ref="wolf", at=(0, 0))], "not a floor cell"),
        ([MemberDef(id="m", kind="monster", ref="wolf", at=(99, 99))], "not a floor cell"),
        ([MemberDef(id="m", kind="monster", ref="dragon", at=(1, 1))], "unknown monster 'dragon'"),
        (
            [
                MemberDef(id="m", kind="monster", ref="wolf", at=(1, 1)),
                MemberDef(id="m", kind="monster", ref="wolf", at=(2, 1)),
            ],
            "duplicate member id 'm'",
        ),
        (
            [
                MemberDef(id="m", kind="monster", ref="wolf", at=(1, 1)),
                MemberDef(id="n", kind="monster", ref="wolf", at=(1, 1)),
            ],
            "shared with another member",
        ),
    ],
)
def test_invalid_encounter_members_are_rejected(
    content: ContentDB, members: list[MemberDef], message_part: str
) -> None:
    with pytest.raises(ContentError, match=re.escape(message_part)):
        _encounter_with(content, members)


def test_encounter_needs_two_parties() -> None:
    with pytest.raises(ValidationError, match="exactly 2 parties"):
        EncounterDef(id="x", map="crossroads", parties=[])


def test_unknown_condition_in_predicate_is_rejected(content: ContentDB) -> None:
    prone = content.conditions["prone"]
    rule_data = prone.rules[0].model_dump(mode="json") | {"when": {"type": "self_has_condition", "condition": "ghost"}}
    rules = [Rule.model_validate(rule_data)]
    with pytest.raises(
        ContentError, match=re.escape("conditions.prone: rules.0.when.condition: unknown condition 'ghost'")
    ):
        content.extend(conditions={"prone": prone.model_copy(update={"rules": rules})})


def test_unknown_condition_in_nested_effect_and_also_apply(content: ContentDB) -> None:
    wolf = content.monsters["wolf"].model_dump(mode="json")
    wolf["attacks"][0]["on_hit"][0]["on_failure"][0]["condition"] = "ghost"
    unconscious = content.conditions["unconscious"].model_copy(update={"also_apply": ["ghost"]})
    with pytest.raises(ContentError) as error:
        content.extend(
            monsters={"wolf": type(content.monsters["wolf"]).model_validate(wolf)},
            conditions={"unconscious": unconscious},
        )
    assert "unknown condition 'ghost'" in str(error.value)
    assert "monsters.wolf: attacks.0.on_hit.0.on_failure.0.condition" in str(error.value)
    assert "conditions.unconscious: also_apply.0" in str(error.value)


def test_ranged_attack_requires_ranges() -> None:
    with pytest.raises(ValidationError, match="require normal_range_ft"):
        AttackDef(id="a", name="A", kind="ranged", to_hit=1, damage="1d4", damage_type="piercing")


@pytest.mark.parametrize("expression", ["foo", "1d0", "__import__('os')", "1d8 +"])
def test_invalid_expression_is_rejected(expression: str) -> None:
    with pytest.raises(ValidationError):
        HealEffect(type="heal", amount=expression)


def test_invalid_weapon_damage_is_rejected() -> None:
    with pytest.raises(ValidationError):
        WeaponDef(id="x", name="X", category="simple", kind="melee", damage="foo", damage_type="fire")


def test_map_rows_must_be_rectangular() -> None:
    with pytest.raises(ValidationError, match="same length"):
        MapDef(id="m", rows=["##", "#"])


def test_monster_tactics_default_to_empty_and_load_from_yaml(content: ContentDB) -> None:
    assert content.monsters["wolf"].tactics.startswith("Pack hunter")
    assert content.monsters["bandit"].tactics.startswith("Cowardly cutthroat")
    plain = MonsterDef.model_validate(content.monsters["wolf"].model_dump(exclude={"tactics"}))
    assert plain.tactics == ""
