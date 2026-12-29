import pytest

from dnd.agents import BasicPolicy
from dnd.content import ContentDB
from dnd.engine import Campaign, Hero, load_game, new_game, save_game
from dnd.engine.campaign import rest, settle_fight
from dnd.engine.state import GameState
from dnd.server.session import Step, run_session

ENCOUNTER = "wolf_ambush"
HERO_PARTY = "heroes"
HERO_IDS = ("aria", "bram")
FIRST_SEED = 2
SECOND_SEED = 3


async def _play(content: ContentDB, campaign: Campaign, seed: int) -> GameState:
    state, _ = new_game(content, ENCOUNTER, seed, heroes=campaign.heroes, hero_party=HERO_PARTY)

    async def emit(step: Step) -> None:
        return None

    return await run_session(state, dict.fromkeys(state.creatures, BasicPolicy()), emit)


@pytest.mark.asyncio
async def test_two_fights_with_one_campaign(content: ContentDB) -> None:
    campaign = Campaign(heroes=tuple(Hero.fresh(content.characters[hero_id]) for hero_id in HERO_IDS))

    first = await _play(content, campaign, FIRST_SEED)
    assert first.outcome is not None
    assert load_game(save_game(first), content).model_dump() == first.model_dump()
    settlement = settle_fight(campaign, first, content=content)
    assert not settlement.restart
    carried = settlement.campaign
    assert any(hero.damage_taken or hero.spent for hero in carried.heroes)

    second_start, _ = new_game(content, ENCOUNTER, SECOND_SEED, heroes=carried.heroes, hero_party=HERO_PARTY)
    for hero in carried.heroes:
        creature = second_start.creatures[hero.definition.id]
        assert creature.hp == creature.max_hp - hero.damage_taken

    rested = rest(carried, content, "long")
    assert all(hero.damage_taken == 0 for hero in rested.heroes)
    second = await _play(content, rested, SECOND_SEED)
    assert second.outcome is not None
    assert load_game(save_game(second), content).model_dump() == second.model_dump()
