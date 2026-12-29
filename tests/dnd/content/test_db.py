import pytest

from dnd.content import ContentDB, default_content


def test_character_problems_empty_for_valid_hero(content: ContentDB) -> None:
    assert content.character_problems(content.characters["aria"].model_copy()) == []


def test_character_problems_reports_unknown_weapon(content: ContentDB) -> None:
    hero = content.characters["aria"].model_copy(update={"weapons": ["no_such_weapon"]})
    problems = content.character_problems(hero)
    assert len(problems) == 1
    assert "unknown weapon 'no_such_weapon'" in problems[0]


@pytest.mark.parametrize(
    ("hero_id", "update", "message"),
    [
        ("wren", {"subclass_id": "champion"}, "subclass of another class"),
        ("aria", {"level": 2}, "subclass below subclass level"),
        ("aria", {"subclass_id": None}, "missing subclass"),
        ("aria", {"choices": {}}, "missing choice"),
        ("ione", {"spells": ["fire_bolt"]}, "spell not in class list"),
    ],
)
def test_character_problems_flags(content: ContentDB, hero_id: str, update: dict[str, object], message: str) -> None:
    hero = content.characters[hero_id].model_copy(update=update)
    problems = content.character_problems(hero)
    assert any(message in problem for problem in problems), problems


@pytest.mark.parametrize("hero_id", list(default_content().characters))
def test_demo_heroes_have_no_problems(content: ContentDB, hero_id: str) -> None:
    assert content.character_problems(content.characters[hero_id]) == []
