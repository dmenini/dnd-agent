from collections.abc import Callable

import pytest
from pydantic import ValidationError

from dnd.content import ContentDB, ContentError, CreationDef, PackageDef, SkillPicks, count_at

CLASS_IDS = ["fighter", "rogue", "barbarian", "wizard", "cleric"]


def test_default_content_has_creation_for_all_classes(content: ContentDB) -> None:
    for class_id in CLASS_IDS:
        assert content.classes[class_id].creation is not None, class_id


@pytest.mark.parametrize(
    ("counts", "level", "expected"),
    [({1: 3}, 1, 3), ({1: 3}, 2, 3), ({1: 3, 4: 4}, 5, 4), ({1: 3}, 0, 0)],
)
def test_count_at_uses_highest_key_at_or_below_level(counts: dict[int, int], level: int, expected: int) -> None:
    assert count_at(counts, level) == expected


def _fighter_creation(content: ContentDB) -> CreationDef:
    creation = content.classes["fighter"].creation
    assert creation is not None
    return creation


def _with_creation(content: ContentDB, **update: object) -> ContentDB:
    fighter = content.classes["fighter"]
    creation = _fighter_creation(content).model_copy(update=update)
    return content.extend(classes={"fighter": fighter.model_copy(update={"creation": creation})})


def _bad_package(content: ContentDB, **update: object) -> ContentDB:
    package = _fighter_creation(content).packages[0].model_copy(update=update)
    return _with_creation(content, packages=[package])


@pytest.mark.parametrize(
    ("build", "message"),
    [
        (lambda content: _bad_package(content, weapons=["no_such_weapon"]), "unknown weapon"),
        (lambda content: _bad_package(content, armor="no_such_armor"), "unknown armor"),
        (lambda content: _bad_package(content, items={"no_such_item": 1}), "unknown item"),
        (lambda content: _with_creation(content, skills=SkillPicks(count=9, options=["arcana"])), r"skills\.count"),
        (lambda content: _with_creation(content, expertise=20), "expertise"),
        (
            lambda content: _with_creation(
                content, recommended_abilities={"str": 15, "dex": 15, "con": 13, "int": 12, "wis": 10, "cha": 8}
            ),
            "recommended_abilities",
        ),
    ],
)
def test_creation_problems(content: ContentDB, build: Callable[[ContentDB], ContentDB], message: str) -> None:
    with pytest.raises(ContentError, match=message):
        build(content)


def test_package_without_proficiency_is_refused(content: ContentDB) -> None:
    wizard = content.classes["wizard"]
    creation = wizard.creation
    assert creation is not None
    package = PackageDef(id="bad", name="Bad", armor="chain_mail", shield=None, weapons=["longsword"])
    broken = wizard.model_copy(update={"creation": creation.model_copy(update={"packages": [package]})})
    with pytest.raises(ContentError, match="no proficiency"):
        content.extend(classes={"wizard": broken})


def test_spell_picks_on_a_class_that_cannot_cast_are_refused(content: ContentDB) -> None:
    wizard_creation = content.classes["wizard"].creation
    assert wizard_creation is not None
    fighter = content.classes["fighter"]
    assert fighter.creation is not None
    broken = fighter.model_copy(
        update={"creation": fighter.creation.model_copy(update={"spells": wizard_creation.spells})}
    )
    with pytest.raises(ContentError, match="cannot cast spells"):
        content.extend(classes={"fighter": broken})


def test_skill_option_the_class_grants_is_refused(content: ContentDB) -> None:
    rogue = content.classes["rogue"]
    creation = rogue.creation
    assert creation is not None
    skills = SkillPicks(count=1, options=["stealth", "athletics"])
    broken = rogue.model_copy(update={"creation": creation.model_copy(update={"skills": skills})})
    with pytest.raises(ContentError, match="already granted"):
        content.extend(classes={"rogue": broken})


def test_negative_package_item_count_is_refused() -> None:
    with pytest.raises(ValidationError, match="items"):
        PackageDef(id="bad", name="Bad", armor=None, shield=None, weapons=[], items={"healing_potion": -1})


def test_negative_skill_pick_count_is_refused() -> None:
    with pytest.raises(ValidationError, match="count"):
        SkillPicks(count=-1, options=[])


def test_negative_expertise_count_is_refused(content: ContentDB) -> None:
    creation = _fighter_creation(content).model_dump()
    with pytest.raises(ValidationError, match="expertise"):
        CreationDef.model_validate({**creation, "expertise": -1})
