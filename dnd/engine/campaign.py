"""Campaign rules between fights: settle a fight, heal and rest. The death and restart policy lives only here."""

from typing import Literal

from pydantic import BaseModel, ConfigDict

from dnd.content import ContentDB
from dnd.engine.heroes import Campaign, Hero
from dnd.engine.setup import resource_recharge
from dnd.engine.state import Creature, GameState

EXHAUSTION = "exhaustion"


class FightSettlement(BaseModel):
    """The campaign after a fight. With `restart`, the caller plays the fight again with a new seed."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    campaign: Campaign
    restart: bool


def settle_fight(campaign: Campaign, state: GameState, *, content: ContentDB) -> FightSettlement:
    """Take the result of a finished fight back into the campaign.

    Only HP, resources, items and exhaustion carry over. Conditions, concentration, summons and positions do not.
    A defeat leaves the campaign as it was and asks for a restart.
    """
    outcome = state.outcome
    if outcome is None:
        msg = "the fight is not over"
        raise ValueError(msg)
    if state.hero_party is None:
        msg = "the fight did not start from campaign heroes"
        raise ValueError(msg)
    if outcome.result != "disengaged" and outcome.winner != state.hero_party:
        return FightSettlement(campaign=campaign, restart=True)
    _check_heroes(campaign, content)
    settled = campaign
    for hero in state.heroes or ():
        hero_id = hero.definition.id
        if not any(existing.definition.id == hero_id for existing in campaign.heroes):
            msg = f"hero '{hero_id}' fought but is not in the campaign"
            raise ValueError(msg)
        settled = settled.replace(_settle_hero(campaign.hero(hero_id), state.creatures[hero_id]))
    return FightSettlement(campaign=settled, restart=False)


def _check_heroes(campaign: Campaign, content: ContentDB) -> None:
    problems = [problem for hero in campaign.heroes for problem in content.character_problems(hero.definition)]
    if problems:
        msg = "invalid hero: " + "; ".join(problems)
        raise ValueError(msg)


def _settle_hero(hero: Hero, creature: Creature) -> Hero:
    """A dead hero returns at 1 HP. A hero at 0 HP is stabilized at 0 HP."""
    hp = 1 if creature.dead else creature.hp
    spent = {
        resource_id: maximum - creature.resources.get(resource_id, maximum)
        for resource_id, maximum in creature.max_resources.items()
        if maximum - creature.resources.get(resource_id, maximum) > 0
    }
    # Limit: `add_condition` refreshes an instance with the same (caster, source), so two exhaustion gains from one
    # source in a fight count once here.
    exhaustion = sum(1 for active in creature.conditions if active.condition == EXHAUSTION)
    return hero.model_copy(
        update={
            "damage_taken": max(0, creature.max_hp - hp),
            "spent": spent,
            "items": dict(creature.items),
            "exhaustion": exhaustion,
        }
    )


def heal_hero(campaign: Campaign, hero_id: str, amount: int) -> Campaign:
    """Lower the damage a hero has taken."""
    if amount < 0:
        msg = f"cannot heal a negative amount ({amount})"
        raise ValueError(msg)
    hero = campaign.hero(hero_id)
    return campaign.replace(hero.model_copy(update={"damage_taken": max(0, hero.damage_taken - amount)}))


def rest(campaign: Campaign, content: ContentDB, kind: Literal["short", "long"]) -> Campaign:
    """A long rest heals all damage, refills all resources and lowers exhaustion by one level.

    A short rest refills only the resources with a short-rest recharge. It does not heal until hit dice exist.
    """
    _check_heroes(campaign, content)
    rested = campaign
    for hero in campaign.heroes:
        if kind == "long":
            update = {"damage_taken": 0, "spent": {}, "exhaustion": max(0, hero.exhaustion - 1)}
        else:
            recharge = resource_recharge(content, hero.definition)
            update = {"spent": {key: amount for key, amount in hero.spent.items() if recharge.get(key) != "short_rest"}}
        rested = rested.replace(hero.model_copy(update=update))
    return rested
