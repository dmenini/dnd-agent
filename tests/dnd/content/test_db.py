from dnd.content import ContentDB


def test_character_problems_empty_for_valid_hero(content: ContentDB) -> None:
    assert content.character_problems(content.characters["aria"].model_copy()) == []


def test_character_problems_reports_unknown_weapon(content: ContentDB) -> None:
    hero = content.characters["aria"].model_copy(update={"weapons": ["no_such_weapon"]})
    problems = content.character_problems(hero)
    assert len(problems) == 1
    assert "unknown weapon 'no_such_weapon'" in problems[0]
