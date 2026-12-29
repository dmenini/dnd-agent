from collections.abc import Callable

import pytest

from dnd.content import default_content
from dnd.engine.creation import Answer, CreationDraft, answer, current_step, finish
from dnd.engine.heroes import Campaign, Hero, HeroProfile
from dnd.server.campaigns import MAX_PARTY, CampaignError, CampaignRegistry
from tests.dnd.engine.creation_helpers import first_legal_answer

CONTENT = default_content()


def make_hero(name: str, taken_ids: tuple[str, ...] = ()) -> Hero:
    draft = answer(CONTENT, CreationDraft(), Answer(kind="class", picks=("fighter",)))
    while current_step(CONTENT, draft).kind != "profile":
        draft = answer(CONTENT, draft, first_legal_answer(CONTENT, draft))
    draft = answer(CONTENT, draft, Answer(kind="profile", profile=HeroProfile(name=name)))
    draft = answer(CONTENT, draft, Answer(kind="review"))
    return finish(CONTENT, draft, taken_ids=taken_ids)


def test_add_hero_creates_then_extends() -> None:
    registry = CampaignRegistry(CONTENT)
    campaign_id, first = registry.add_hero(None, make_hero("Aria"))
    same_id, second = registry.add_hero(campaign_id, make_hero("Bram"))
    assert same_id == campaign_id
    assert len(first.heroes) == 1
    assert [hero.definition.id for hero in second.heroes] == ["hero_aria", "hero_bram"]
    assert registry.get(campaign_id) == second


def test_fifth_hero_is_refused() -> None:
    registry = CampaignRegistry(CONTENT)
    campaign_id: str | None = None
    for number in range(MAX_PARTY):
        campaign_id, _ = registry.add_hero(campaign_id, make_hero(f"Hero {number}"))
    with pytest.raises(CampaignError) as raised:
        registry.add_hero(campaign_id, make_hero("Extra"))
    assert raised.value.code == "party_full"
    assert len(registry.get(campaign_id or "").heroes) == MAX_PARTY


@pytest.mark.parametrize(
    "call",
    [
        lambda registry: registry.get("nope"),
        lambda registry: registry.add_hero("nope", make_hero("Aria")),
        lambda registry: registry.taken_ids("nope"),
    ],
    ids=["get", "add_hero", "taken_ids"],
)
def test_unknown_campaign_is_refused(call: Callable[[CampaignRegistry], object]) -> None:
    registry = CampaignRegistry(CONTENT)
    with pytest.raises(CampaignError) as raised:
        call(registry)
    assert raised.value.code == "no_campaign"


def test_taken_ids() -> None:
    registry = CampaignRegistry(CONTENT)
    assert registry.taken_ids(None) == []
    campaign_id, _ = registry.add_hero(None, make_hero("Aria"))
    assert registry.taken_ids(campaign_id) == ["hero_aria"]


def _other_version() -> Campaign:
    return Campaign(heroes=(make_hero("Aria"),), campaign_version="0.0.0-other")


def _unknown_weapon() -> Campaign:
    hero = make_hero("Aria")
    definition = hero.definition.model_copy(update={"weapons": ["not_a_weapon"]})
    return Campaign(heroes=(hero.model_copy(update={"definition": definition}),))


def _too_many_heroes() -> Campaign:
    heroes: list[Hero] = []
    for number in range(MAX_PARTY + 1):
        heroes.append(make_hero(f"Hero {number}", tuple(hero.definition.id for hero in heroes)))
    return Campaign(heroes=tuple(heroes))


@pytest.mark.parametrize("build", [_other_version, _unknown_weapon, _too_many_heroes])
def test_load_refuses(build: Callable[[], Campaign]) -> None:
    with pytest.raises(CampaignError) as raised:
        CampaignRegistry(CONTENT).load(build())
    assert raised.value.code == "bad_campaign"


def test_load_roundtrip() -> None:
    registry = CampaignRegistry(CONTENT)
    campaign_id, saved = registry.add_hero(None, make_hero("Aria"))
    restored = Campaign.model_validate_json(saved.model_dump_json())
    new_id = registry.load(restored)
    assert new_id != campaign_id
    assert registry.get(new_id) == saved
