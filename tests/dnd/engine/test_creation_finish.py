import random

import pytest

from dnd.content import ContentDB
from dnd.engine import new_game
from dnd.engine.creation import Answer, CreationDraft, IllegalAnswer, answer, current_step, finish, recommended_answers
from dnd.engine.heroes import HeroProfile
from tests.dnd.engine.creation_helpers import first_legal_answer

CLASS_IDS = ["fighter", "rogue", "barbarian", "wizard", "cleric"]
SEEDS = [1, 2, 3]


def _rng(seed: int) -> random.Random:
    return random.Random(seed)  # noqa: S311  (test data, not security)


def _complete(content: ContentDB, class_id: str, rng: random.Random, level: int = 1) -> CreationDraft:
    draft = answer(content, CreationDraft(level=level), Answer(kind="class", picks=(class_id,)))
    while True:
        try:
            current_step(content, draft)
        except IllegalAnswer:
            return draft
        draft = answer(content, draft, first_legal_answer(content, draft, rng))


@pytest.mark.parametrize("seed", SEEDS)
@pytest.mark.parametrize("class_id", CLASS_IDS)
def test_every_class_path_makes_a_valid_hero(content: ContentDB, class_id: str, seed: int) -> None:
    hero = finish(content, _complete(content, class_id, _rng(seed)))
    assert content.character_problems(hero.definition) == []
    assert hero.profile is not None
    state, _ = new_game(content, "wolf_ambush", 1, heroes=[hero], hero_party="heroes")
    assert state.creatures[hero.definition.id].hp > 0


@pytest.mark.parametrize("class_id", ["wizard", "cleric", "rogue"])
def test_level_two_path_makes_a_valid_hero(content: ContentDB, class_id: str) -> None:
    hero = finish(content, _complete(content, class_id, _rng(1), level=2))
    assert content.character_problems(hero.definition) == []
    assert hero.definition.level == 2


@pytest.mark.parametrize(
    ("name", "taken", "expected"),
    [
        ("Aria Vale", (), "hero_aria_vale"),
        ("???", (), "hero_hero"),
        ("A" * 40, (), "hero_" + "a" * 24),
        ("Aria Vale", ("hero_aria_vale",), "hero_aria_vale_2"),
        ("Aria Vale", ("hero_aria_vale", "hero_aria_vale_2"), "hero_aria_vale_3"),
    ],
)
def test_slug_cases(content: ContentDB, name: str, taken: tuple[str, ...], expected: str) -> None:
    draft = _complete(content, "fighter", _rng(1))
    draft = draft.model_copy(update={"profile": HeroProfile(name=name)})
    assert finish(content, draft, taken).definition.id == expected


def test_finish_requires_complete_draft(content: ContentDB) -> None:
    draft = answer(content, CreationDraft(), Answer(kind="class", picks=("fighter",)))
    with pytest.raises(IllegalAnswer, match="creation is not complete"):
        finish(content, draft)


def test_finish_reports_problems_of_a_bad_draft(content: ContentDB) -> None:
    draft = _complete(content, "wizard", _rng(1)).model_copy(update={"spells": ("fire_bolt",)})
    with pytest.raises(IllegalAnswer, match="spell"):
        finish(content, draft)


@pytest.mark.parametrize(
    ("class_id", "level", "has_leveled_spells"),
    [("wizard", 4, False), ("wizard", 5, False), ("cleric", 4, False), ("cleric", 5, True)],
)
def test_leveled_spells_follow_the_exact_slot_row(
    content: ContentDB, class_id: str, level: int, has_leveled_spells: bool
) -> None:
    draft = _complete(content, class_id, _rng(1), level=level)
    assert ("spells" in draft.trail) is has_leveled_spells
    hero = finish(content, draft)
    assert content.character_problems(hero.definition) == []
    has_leveled = any(content.spells[spell_id].level > 0 for spell_id in hero.definition.spells)
    assert has_leveled is has_leveled_spells


@pytest.mark.parametrize("package_id", [None, "no_such_package"])
def test_finish_refuses_a_missing_or_unknown_package(content: ContentDB, package_id: str | None) -> None:
    draft = _complete(content, "fighter", _rng(1)).model_copy(update={"package_id": package_id})
    with pytest.raises(IllegalAnswer, match="equipment package"):
        finish(content, draft)


def test_unknown_class_id_is_an_illegal_answer(content: ContentDB) -> None:
    draft = CreationDraft(class_id="no_such_class", trail=("class",))
    with pytest.raises(IllegalAnswer, match="unknown class"):
        current_step(content, draft)


def test_wizard_recommended_constitution_is_at_least_twelve(content: ContentDB) -> None:
    assert recommended_answers(content, "wizard")["con"] >= 12
