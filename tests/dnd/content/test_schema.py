import re
from collections.abc import Callable, Mapping, Sequence
from typing import get_args

import pytest
from pydantic import ValidationError

from dnd.content import (
    SKILL_ABILITY,
    AttackDef,
    ClassDef,
    ConditionDef,
    ContentDB,
    ContentError,
    EncounterDef,
    FeatureDef,
    MapDef,
    MemberDef,
    MonsterDef,
    PartyDef,
    Skill,
    Spellcasting,
    SpellDef,
    SpellPicks,
    TriggerDef,
    WeaponDef,
)
from dnd.content.schema.effects import HealEffect
from dnd.content.schema.rules import QueryKind, Rule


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


def test_unknown_condition_in_remove_condition_list(content: ContentDB) -> None:
    wolf = content.monsters["wolf"].model_dump(mode="json")
    wolf["attacks"][0]["on_hit"] = [{"type": "remove_condition", "conditions": ["prone", "ghost"]}]
    with pytest.raises(ContentError, match=re.escape("attacks.0.on_hit.0.conditions.1: unknown condition 'ghost'")):
        content.extend(monsters={"wolf": type(content.monsters["wolf"]).model_validate(wolf)})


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


def test_map_rejects_unknown_cell_character() -> None:
    with pytest.raises(ValidationError, match="','"):
        MapDef(id="m", rows=["#.x#"])


def test_encounter_member_may_stand_on_concealed_cell(content: ContentDB) -> None:
    concealed_map = MapDef(id="hedge", rows=["#####", "#.,.#", "#####"])
    encounter = EncounterDef(
        id="hedge_test",
        map="hedge",
        parties=[
            PartyDef(id="a", name="A", members=[MemberDef(id="m", kind="monster", ref="wolf", at=(2, 1))]),
            PartyDef(id="b", name="B", members=[]),
        ],
    )
    loaded = content.extend(maps={"hedge": concealed_map}, encounters={"hedge_test": encounter})
    assert "hedge_test" in loaded.encounters


def test_monster_tactics_default_to_empty_and_load_from_yaml(content: ContentDB) -> None:
    assert content.monsters["wolf"].tactics.startswith("Pack hunter")
    assert content.monsters["bandit"].tactics.startswith("Cowardly cutthroat")
    plain = MonsterDef.model_validate(content.monsters["wolf"].model_dump(exclude={"tactics"}))
    assert plain.tactics == ""


FIRE_BOLT: dict[str, object] = {
    "id": "fire_bolt",
    "name": "Fire Bolt",
    "description": "A mote of fire.",
    "level": 0,
    "school": "evocation",
    "cost": "action",
    "range_ft": 120,
    "target": {"type": "creature"},
    "attack": "ranged",
    "damage": {"amount": "1d10", "damage_type": "fire"},
}


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"attack": "ranged", "save": {"ability": "dex"}}, "attack and save"),
        ({"target": {"type": "area", "shape": "cone", "size_ft": 15, "origin": "self"}, "attack": "ranged"}, "attack"),
        ({"level": 1, "cantrip_scaling": {5: "2d10"}}, "cantrip_scaling"),
        ({"upcast": {"damage": "1d6"}}, "upcast"),
        ({"level": 1, "upcast": {"damage": "1d6 + 1"}}, "dice term"),
        ({"target": {"type": "cell"}}, "cell and self"),
    ],
)
def test_invalid_spell(changes: dict[str, object], message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        SpellDef.model_validate({**FIRE_BOLT, **changes})


def test_valid_spell() -> None:
    assert SpellDef.model_validate(FIRE_BOLT).id == "fire_bolt"


def _wizard_with_slots(content: ContentDB, slots: dict[int, list[int]]) -> ContentDB:
    fighter = content.classes["fighter"]
    assert fighter.creation is not None
    creation = fighter.creation.model_copy(update={"spells": SpellPicks(cantrips={}, known={}, options=[])})
    wizard = fighter.model_copy(update={"spellcasting": Spellcasting(ability="int", slots=slots), "creation": creation})
    return content.extend(classes={"fighter": wizard}, spells={"fire_bolt": SpellDef.model_validate(FIRE_BOLT)})


def test_character_with_unknown_spell(content: ContentDB) -> None:
    aria = content.characters["aria"].model_copy(update={"spells": ["nope"]})
    with pytest.raises(ContentError, match=re.escape("characters.aria: spells.0: unknown spell 'nope'")):
        _wizard_with_slots(content, {1: [2]}).extend(characters={"aria": aria})


def test_character_spell_without_spellcasting(content: ContentDB) -> None:
    aria = content.characters["aria"].model_copy(update={"spells": ["fire_bolt"]})
    with pytest.raises(ContentError, match=re.escape("characters.aria: spells: class 'fighter' has no spellcasting")):
        content.extend(characters={"aria": aria}, spells={"fire_bolt": SpellDef.model_validate(FIRE_BOLT)})


@pytest.mark.parametrize("slots", [{}, {1: [2]}])
def test_character_spell_above_slot_level(content: ContentDB, slots: dict[int, list[int]]) -> None:
    level_two = SpellDef.model_validate({**FIRE_BOLT, "id": "scorch", "level": 2})
    database = _wizard_with_slots(content, slots).extend(spells={"scorch": level_two})
    aria = database.characters["aria"].model_copy(update={"spells": ["scorch"]})
    with pytest.raises(ContentError, match=re.escape("characters.aria: spells.0: spell 'scorch'")):
        database.extend(characters={"aria": aria})


def test_unknown_weapon_proficiency(content: ContentDB) -> None:
    fighter = content.classes["fighter"].model_copy(update={"weapon_proficiencies": ["simple", "laser"]})
    with pytest.raises(
        ContentError, match=re.escape("classes.fighter: weapon_proficiencies.1: unknown weapon 'laser'")
    ):
        content.extend(classes={"fighter": fighter})


@pytest.mark.parametrize("affects", ["attack_roll", "saving_throw", "damage_roll"])
def test_dice_in_add_are_allowed_for_rolls(affects: QueryKind) -> None:
    assert Rule(affects=affects, add="1d4").add == "1d4"


@pytest.mark.parametrize("affects", ["armor_class", "speed"])
def test_dice_in_add_are_rejected_outside_rolls(affects: QueryKind) -> None:
    with pytest.raises(ValidationError):
        Rule(affects=affects, add="1d4")


def test_damage_types_are_rejected_outside_damage_taken() -> None:
    with pytest.raises(ValidationError):
        Rule(affects="speed", resist=["slashing"])


@pytest.mark.parametrize(
    "fields",
    [
        {"add": 2},
        {"set": 0},
        {"advantage": True},
        {"disadvantage": True},
        {"auto_fail": True},
        {"auto_crit": True},
        {"ability": "str"},
    ],
)
def test_damage_taken_allows_only_damage_type_fields(fields: dict[str, object]) -> None:
    with pytest.raises(ValidationError, match="damage_taken allows only"):
        Rule.model_validate({"affects": "damage_taken", "resist": ["slashing"], **fields})


def test_damage_taken_accepts_damage_types_and_a_predicate() -> None:
    rule = Rule.model_validate(
        {
            "affects": "damage_taken",
            "resist": ["slashing"],
            "immune": ["poison"],
            "vulnerable": ["fire"],
            "when": {"type": "attack_is_ranged"},
        }
    )
    assert rule.resist == ["slashing"]


def test_incoming_scope_is_rejected_for_damage_taken() -> None:
    with pytest.raises(ValidationError, match="use scope self"):
        Rule(affects="damage_taken", scope="incoming", resist=["slashing"])


@pytest.mark.parametrize(
    ("fields", "message_part"),
    [
        ({"on": "took_damage", "ask": True}, "ask: true is not supported"),
        ({"on": "turn_start", "condition": "blessed"}, "condition is allowed only for condition_ended"),
        ({"on": "turn_end", "target": "other"}, "target: other is not allowed for turn_end"),
    ],
)
def test_invalid_triggers_are_rejected(fields: dict[str, object], message_part: str) -> None:
    with pytest.raises(ValidationError, match=re.escape(message_part)):
        TriggerDef.model_validate({"effects": [], **fields})


DAMAGE_RULE_CONDITION = ConditionDef.model_validate(
    {
        "id": "vengeful",
        "name": "Vengeful",
        "description": "Test",
        "rules": [{"affects": "damage_roll", "add": "damage // 2"}],
    }
)
DAMAGE_TRIGGER_CONDITION = ConditionDef.model_validate(
    {
        "id": "vengeful",
        "name": "Vengeful",
        "description": "Test",
        "triggers": [
            {
                "on": "took_damage",
                "effects": [
                    {
                        "type": "save",
                        "ability": "con",
                        "dc": "damage // 2",
                        "on_failure": [{"type": "heal", "amount": "damage"}],
                    }
                ],
            }
        ],
    }
)


def test_damage_variable_outside_a_trigger_is_rejected(content: ContentDB) -> None:
    with pytest.raises(
        ContentError, match=re.escape("conditions.vengeful: rules.0.add: the variable 'damage' is allowed only")
    ):
        content.extend(conditions={"vengeful": DAMAGE_RULE_CONDITION})


def test_damage_variable_in_a_spell_amount_is_rejected(content: ContentDB, make_spell: Callable[..., SpellDef]) -> None:
    spell = make_spell("echo", damage={"amount": "damage", "damage_type": "fire"})
    with pytest.raises(ContentError, match=re.escape("spells.echo: damage.amount")):
        content.extend(spells={"echo": spell})


def test_damage_variable_inside_trigger_effects_is_accepted(content: ContentDB) -> None:
    extended = content.extend(conditions={"vengeful": DAMAGE_TRIGGER_CONDITION})
    assert "vengeful" in extended.conditions


def test_skill_ability_covers_every_skill() -> None:
    assert set(SKILL_ABILITY) == set(get_args(Skill))


def test_expertise_needs_proficiency(content: ContentDB) -> None:
    aria = content.characters["aria"]
    with pytest.raises(ContentError, match="expertise"):
        content.extend(characters={"aria": aria.model_copy(update={"expertise": ["stealth"]})})
    content.extend(characters={"aria": aria.model_copy(update={"skills": ["stealth"], "expertise": ["stealth"]})})


def test_expertise_accepts_class_skill(content: ContentDB) -> None:
    aria = content.characters["aria"]
    class_def = content.classes[aria.class_id].model_copy(update={"skills": ["stealth"]})
    content.extend(
        classes={class_def.id: class_def}, characters={"aria": aria.model_copy(update={"expertise": ["stealth"]})}
    )


def _class_with_features(content: ContentDB, features: Sequence[Mapping[str, object]]) -> ClassDef:
    return content.classes["fighter"].model_copy(
        update={"id": "tester", "features": [FeatureDef.model_validate(feature) for feature in features]}
    )


def test_replaces_must_name_existing_feature(content: ContentDB) -> None:
    features = [{"id": "second", "name": "Second", "description": "x", "level": 3, "replaces": "missing"}]
    with pytest.raises(ContentError, match=re.escape("classes.tester: features.second: replaces: unknown feature")):
        content.extend(classes={"tester": _class_with_features(content, features)})


def test_feature_cannot_replace_itself(content: ContentDB) -> None:
    features = [{"id": "loop", "name": "Loop", "description": "x", "level": 3, "replaces": "loop"}]
    with pytest.raises(ContentError, match=re.escape("features.loop: replaces: a feature cannot replace itself")):
        content.extend(classes={"tester": _class_with_features(content, features)})


def test_replaces_naming_a_feature_of_the_class_is_accepted(content: ContentDB) -> None:
    features: list[dict[str, object]] = [
        {"id": "first", "name": "First", "description": "x"},
        {"id": "second", "name": "Second", "description": "x", "level": 3, "replaces": "first"},
    ]
    content.extend(classes={"tester": _class_with_features(content, features)})


WEAPON_DAMAGE = {"type": "damage", "amount": "1d6", "damage_type": "weapon"}


def test_weapon_damage_type_is_accepted_in_attack_triggers(content: ContentDB) -> None:
    trigger = {"on": "made_attack", "target": "other", "effects": [WEAPON_DAMAGE]}
    features = [{"id": "edge", "name": "Edge", "description": "x", "triggers": [trigger]}]
    content.extend(classes={"tester": _class_with_features(content, features)})


@pytest.mark.parametrize("hook", ["turn_start", "turn_end", "dealt_damage", "took_damage"])
def test_weapon_damage_type_is_rejected_in_other_triggers(content: ContentDB, hook: str) -> None:
    trigger = {"on": hook, "effects": [WEAPON_DAMAGE]}
    features = [{"id": "edge", "name": "Edge", "description": "x", "triggers": [trigger]}]
    with pytest.raises(ContentError, match="the damage type 'weapon' is allowed only"):
        content.extend(classes={"tester": _class_with_features(content, features)})


def test_weapon_damage_type_is_rejected_in_spells(content: ContentDB, make_spell: Callable[..., SpellDef]) -> None:
    spell = make_spell("edge", damage={"amount": "1d6", "damage_type": "fire"}, effects=[WEAPON_DAMAGE])
    with pytest.raises(ContentError, match="the damage type 'weapon' is allowed only"):
        content.extend(spells={"edge": spell})


SUMMON_EFFECT: dict[str, object] = {
    "type": "summon",
    "monster": "wolf",
    "control": "own_turn",
    "until": {"type": "rounds", "rounds": 10},
}


def test_summon_effect_rejects_unknown_monster(content: ContentDB, make_spell: Callable[..., SpellDef]) -> None:
    spell = make_spell("call_beast", target={"type": "cell"}, effects=[{**SUMMON_EFFECT, "monster": "griffon"}])
    with pytest.raises(ContentError, match="griffon"):
        content.extend(spells={"call_beast": spell})


def test_concentration_summon_spell_is_valid(make_spell: Callable[..., SpellDef]) -> None:
    spell = make_spell("call_beast", level=1, concentration=True, target={"type": "cell"}, effects=[SUMMON_EFFECT])
    assert spell.concentration


def test_concentration_on_cell_needs_a_summon(make_spell: Callable[..., SpellDef]) -> None:
    with pytest.raises(ValidationError, match="needs a summon effect"):
        make_spell("call_beast", concentration=True, target={"type": "cell"})


@pytest.mark.parametrize(
    ("field", "value", "path"),
    [
        (
            "traits",
            [
                {
                    "id": "howl",
                    "name": "Howl",
                    "description": "x",
                    "triggers": [{"on": "turn_start", "effects": [SUMMON_EFFECT]}],
                }
            ],
            "traits.0.triggers.0.effects.0",
        ),
        (
            "attacks",
            [
                {
                    "id": "bite",
                    "name": "Bite",
                    "kind": "melee",
                    "to_hit": 4,
                    "damage": "1d4",
                    "damage_type": "piercing",
                    "on_hit": [SUMMON_EFFECT],
                }
            ],
            "attacks.0.on_hit.0",
        ),
    ],
)
def test_summon_effect_outside_a_spell_is_rejected(content: ContentDB, field: str, value: object, path: str) -> None:
    howler = MonsterDef.model_validate({**content.monsters["wolf"].model_dump(), "id": "howler", field: value})
    with pytest.raises(ContentError, match=re.escape(f"monsters.howler: {path}: a summon effect is allowed only")):
        content.extend(monsters={"howler": howler})


def test_summon_nested_in_a_save_outcome_is_rejected(content: ContentDB, make_spell: Callable[..., SpellDef]) -> None:
    nested = {"type": "save", "ability": "dex", "dc": "10", "on_failure": [SUMMON_EFFECT]}
    spell = make_spell("call_beast", level=1, target={"type": "cell"}, effects=[nested])
    with pytest.raises(ContentError, match=re.escape("spells.call_beast: effects.0.on_failure.0: a summon effect")):
        content.extend(spells={"call_beast": spell})
