from collections.abc import Mapping

import pytest

from dnd.content import ContentDB
from dnd.engine import new_game
from dnd.engine.campaign import heal_hero, rest, settle_fight
from dnd.engine.events import EncounterResult
from dnd.engine.heroes import Campaign, Hero
from dnd.engine.setup import resource_recharge
from dnd.engine.state import ActiveCondition, Concentration, Creature, GameState, Outcome, SummonInfo

ENCOUNTER = "wolf_ambush"
SEED = 1
HERO_PARTY = "heroes"
HERO_IDS = ("aria", "wren")


def _campaign(content: ContentDB) -> Campaign:
    return Campaign(heroes=tuple(Hero.fresh(content.characters[hero_id]) for hero_id in HERO_IDS))


def _fight(
    content: ContentDB,
    campaign: Campaign,
    changes: Mapping[str, Mapping[str, object]] | None = None,
    *,
    result: EncounterResult = "victory",
    winner: str | None = HERO_PARTY,
    extra: dict[str, Creature] | None = None,
) -> GameState:
    """A started fight of the campaign, ended with the given outcome after `changes` to some creatures."""
    state, _ = new_game(content, ENCOUNTER, SEED, heroes=campaign.heroes, hero_party=HERO_PARTY)
    creatures = {
        creature_id: creature.model_copy(update=(changes or {}).get(creature_id, {}))
        for creature_id, creature in state.creatures.items()
    }
    creatures.update(extra or {})
    return state.model_copy(update={"creatures": creatures, "outcome": Outcome(result=result, winner=winner, round=3)})


def test_settle_requires_outcome(content: ContentDB) -> None:
    campaign = _campaign(content)
    state, _ = new_game(content, ENCOUNTER, SEED, heroes=campaign.heroes, hero_party=HERO_PARTY)
    with pytest.raises(ValueError, match="the fight is not over"):
        settle_fight(campaign, state)


def test_settle_requires_a_campaign_fight(content: ContentDB) -> None:
    state, _ = new_game(content, ENCOUNTER, SEED)
    ended = state.model_copy(update={"outcome": Outcome(winner=HERO_PARTY, round=1)})
    with pytest.raises(ValueError, match="did not start from campaign heroes"):
        settle_fight(_campaign(content), ended)


def test_win_carries_hp_spent_items(content: ContentDB) -> None:
    campaign = _campaign(content)
    state = _fight(content, campaign)
    aria, wren = state.creatures["aria"], state.creatures["wren"]
    changes: dict[str, dict[str, object]] = {
        "aria": {
            "hp": aria.max_hp - 7,
            "items": {"potion_of_healing": 1},
            "resources": {**aria.resources, "second_wind": 0},
        },
        "wren": {"resources": {**wren.resources, "spell_slot_1": wren.resources["spell_slot_1"] - 2}},
    }
    settlement = settle_fight(campaign, _fight(content, campaign, changes))
    assert not settlement.restart
    assert settlement.campaign.hero("aria").damage_taken == 7
    assert settlement.campaign.hero("aria").spent == {"second_wind": 1}
    assert settlement.campaign.hero("aria").items == {"potion_of_healing": 1}
    assert settlement.campaign.hero("wren").spent == {"spell_slot_1": 2}
    assert settlement.campaign.hero("wren").damage_taken == 0


def test_dead_hero_returns_at_one_hp(content: ContentDB) -> None:
    campaign = _campaign(content)
    max_hp = (
        new_game(content, ENCOUNTER, SEED, heroes=campaign.heroes, hero_party=HERO_PARTY)[0].creatures["aria"].max_hp
    )
    state = _fight(content, campaign, {"aria": {"hp": 0, "dead": True}})
    hero = settle_fight(campaign, state).campaign.hero("aria")
    assert (hero.damage_taken, hero.dead) == (max_hp - 1, False)


def test_hero_at_zero_hp_is_stabilized_at_zero(content: ContentDB) -> None:
    campaign = _campaign(content)
    state = _fight(content, campaign, {"aria": {"hp": 0}})
    hero = settle_fight(campaign, state).campaign.hero("aria")
    assert hero.damage_taken == state.creatures["aria"].max_hp
    assert not hero.dead


def test_defeat_restarts_with_unchanged_campaign(content: ContentDB) -> None:
    campaign = _campaign(content)
    state = _fight(content, campaign, {"aria": {"hp": 0}}, winner="raiders")
    settlement = settle_fight(campaign, state)
    assert settlement.restart
    assert settlement.campaign == campaign


def test_disengaged_counts_as_survival(content: ContentDB) -> None:
    campaign = _campaign(content)
    state = _fight(content, campaign, {"aria": {"hp": 1}}, result="disengaged", winner=None)
    settlement = settle_fight(campaign, state)
    assert not settlement.restart
    assert settlement.campaign.hero("aria").damage_taken == state.creatures["aria"].max_hp - 1


def test_conditions_concentration_and_summons_do_not_carry(content: ContentDB) -> None:
    campaign = _campaign(content)
    state = _fight(content, campaign)
    aria = state.creatures["aria"]
    summon = aria.model_copy(
        update={
            "id": "familiar",
            "summon": SummonInfo(owner="aria", control="own_turn", targetable=True, sees=True, blocks=False),
        }
    )
    changes = {
        "aria": {
            "conditions": [ActiveCondition(condition="hidden", source="aria", stealth_dc=12)],
            "concentration": Concentration(spell="bless"),
        }
    }
    settlement = settle_fight(campaign, _fight(content, campaign, changes, extra={"familiar": summon}))
    assert settlement.campaign.hero("aria") == campaign.hero("aria")
    assert [hero.definition.id for hero in settlement.campaign.heroes] == list(HERO_IDS)


@pytest.mark.parametrize("levels", [1, 2])
def test_exhaustion_carries(content: ContentDB, levels: int) -> None:
    campaign = _campaign(content)
    conditions = [ActiveCondition(condition="exhaustion", source=f"s{level}") for level in range(levels)]
    conditions.append(ActiveCondition(condition="hidden", source="aria", stealth_dc=12))
    state = _fight(content, campaign, {"aria": {"conditions": conditions}})
    assert settle_fight(campaign, state).campaign.hero("aria").exhaustion == levels


def test_resource_recharge_kinds(content: ContentDB) -> None:
    fighter = resource_recharge(content, content.characters["aria"])
    assert fighter["second_wind"] == "short_rest"
    assert fighter["action_surge"] == "short_rest"
    wizard = resource_recharge(content, content.characters["wren"])
    assert wizard["spell_slot_1"] == "long_rest"


def test_heal_hero_floors_at_zero(content: ContentDB) -> None:
    hurt = _campaign(content).replace(Hero.fresh(content.characters["aria"]).model_copy(update={"damage_taken": 5}))
    assert heal_hero(hurt, "aria", 3).hero("aria").damage_taken == 2
    assert heal_hero(hurt, "aria", 50).hero("aria").damage_taken == 0
    assert hurt.hero("aria").damage_taken == 5


def test_heal_dead_hero_raises(content: ContentDB) -> None:
    dead = _campaign(content).replace(Hero.fresh(content.characters["aria"]).model_copy(update={"dead": True}))
    with pytest.raises(ValueError, match="dead"):
        heal_hero(dead, "aria", 3)


def _worn(content: ContentDB) -> Campaign:
    aria = Hero.fresh(content.characters["aria"]).model_copy(
        update={"damage_taken": 6, "spent": {"second_wind": 1}, "exhaustion": 2}
    )
    wren = Hero.fresh(content.characters["wren"]).model_copy(update={"spent": {"spell_slot_1": 2}, "exhaustion": 0})
    return Campaign(heroes=(aria, wren))


def test_long_rest_restores_everything_and_lowers_exhaustion(content: ContentDB) -> None:
    rested = rest(_worn(content), content, "long")
    aria, wren = rested.hero("aria"), rested.hero("wren")
    assert (aria.damage_taken, aria.spent, aria.exhaustion) == (0, {}, 1)
    assert (wren.spent, wren.exhaustion) == ({}, 0)


def test_short_rest_refills_only_short_rest_resources_and_does_not_heal(content: ContentDB) -> None:
    rested = rest(_worn(content), content, "short")
    aria, wren = rested.hero("aria"), rested.hero("wren")
    assert (aria.damage_taken, aria.spent, aria.exhaustion) == (6, {}, 2)
    assert wren.spent == {"spell_slot_1": 2}


def test_settle_only_the_heroes_that_fought(content: ContentDB) -> None:
    campaign = Campaign(heroes=tuple(Hero.fresh(content.characters[hero_id]) for hero_id in ("aria", "wren", "bram")))
    bram = campaign.hero("bram").model_copy(update={"damage_taken": 4, "exhaustion": 1})
    campaign = campaign.replace(bram)
    fighting = Campaign(heroes=(campaign.hero("aria"), campaign.hero("wren")))
    state = _fight(content, fighting, {"aria": {"hp": 1}})
    settled = settle_fight(campaign, state).campaign
    assert settled.hero("bram") == bram
    assert settled.hero("aria").damage_taken == state.creatures["aria"].max_hp - 1
    assert [hero.definition.id for hero in settled.heroes] == ["aria", "wren", "bram"]


def test_settle_raises_when_a_fought_hero_is_not_in_the_campaign(content: ContentDB) -> None:
    campaign = _campaign(content)
    state = _fight(content, campaign)
    other = Campaign(heroes=(Hero.fresh(content.characters["aria"]), Hero.fresh(content.characters["bram"])))
    with pytest.raises(ValueError, match="wren"):
        settle_fight(other, state)


def test_negative_heal_raises(content: ContentDB) -> None:
    with pytest.raises(ValueError, match="negative"):
        heal_hero(_campaign(content), "aria", -1)


def test_rest_with_unknown_class_raises_value_error(content: ContentDB) -> None:
    definition = content.characters["aria"].model_copy(update={"class_id": "no_such_class"})
    campaign = Campaign(heroes=(Hero.fresh(definition),))
    with pytest.raises(ValueError, match="unknown class 'no_such_class'"):
        rest(campaign, content, "short")


def test_exhaustion_settles_back_and_a_fight_gain_adds_one(content: ContentDB) -> None:
    aria = Hero.fresh(content.characters["aria"]).model_copy(update={"exhaustion": 2})
    campaign = Campaign(heroes=(aria, Hero.fresh(content.characters["wren"])))
    state = _fight(content, campaign)
    carried = state.creatures["aria"].conditions
    assert [(active.condition, active.source) for active in carried] == [
        ("exhaustion", "campaign_1"),
        ("exhaustion", "campaign_2"),
    ]
    assert settle_fight(campaign, state).campaign.hero("aria").exhaustion == 2
    gained = [*carried, ActiveCondition(condition="exhaustion", source="frenzy")]
    state = _fight(content, campaign, {"aria": {"conditions": gained}})
    assert settle_fight(campaign, state).campaign.hero("aria").exhaustion == 3
