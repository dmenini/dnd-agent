import pytest
from pydantic import ValidationError

from dnd.content import ContentDB
from dnd.engine.heroes import Campaign, Hero, HeroProfile


def test_campaign_rejects_empty_heroes() -> None:
    with pytest.raises(ValidationError, match="at least one hero"):
        Campaign(heroes=())


def test_campaign_rejects_duplicate_hero_ids(content: ContentDB) -> None:
    hero = Hero.fresh(content.characters["aria"])
    with pytest.raises(ValidationError, match="duplicate hero id 'aria'"):
        Campaign(heroes=(hero, hero))


def test_hero_fresh_copies_items(content: ContentDB) -> None:
    definition = content.characters["aria"].model_copy(update={"items": {"potion_of_healing": 1}})
    hero = Hero.fresh(definition)
    definition.items["potion_of_healing"] = 5
    assert hero.items == {"potion_of_healing": 1}


def test_replace_returns_new_campaign(content: ContentDB) -> None:
    campaign = Campaign(heroes=(Hero.fresh(content.characters["aria"]), Hero.fresh(content.characters["bram"])))
    hurt = campaign.hero("aria").model_copy(update={"damage_taken": 4})
    updated = campaign.replace(hurt)
    assert updated.hero("aria").damage_taken == 4
    assert campaign.hero("aria").damage_taken == 0
    assert [hero.definition.id for hero in updated.heroes] == ["aria", "bram"]


def test_hero_rejects_negative_damage(content: ContentDB) -> None:
    with pytest.raises(ValidationError):
        Hero(definition=content.characters["aria"], damage_taken=-1, items={})


PROFILE_CAPS = {"name": 40, "icon": 8, "backstory": 2000, "personality": 500, "alignment": 40, "summary": 300}


@pytest.mark.parametrize("field", list(PROFILE_CAPS))
def test_profile_caps_lengths(field: str) -> None:
    HeroProfile(**{"name": "Aria", field: "x" * PROFILE_CAPS[field]})
    with pytest.raises(ValidationError):
        HeroProfile(**{"name": "Aria", field: "x" * (PROFILE_CAPS[field] + 1)})


def test_hero_fresh_keeps_profile(content: ContentDB) -> None:
    profile = HeroProfile(name="Aria Vale", backstory="A sellsword.")
    assert Hero.fresh(content.characters["aria"], profile).profile == profile
    assert Hero.fresh(content.characters["aria"]).profile is None
