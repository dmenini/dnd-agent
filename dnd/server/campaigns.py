"""Campaigns in memory by id. A campaign file is the `Campaign` JSON."""

import secrets
from typing import Final, Literal

from dnd.content import ContentDB
from dnd.engine.creation import IllegalAnswer
from dnd.engine.heroes import CAMPAIGN_VERSION, Campaign, Hero

MAX_PARTY: Final = 4


class CampaignError(IllegalAnswer):
    """A campaign refusal. It is an `IllegalAnswer` too, so the creation tools report it as a message."""

    def __init__(self, code: Literal["no_campaign", "party_full", "bad_campaign"], message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class CampaignRegistry:
    def __init__(self, content: ContentDB) -> None:
        self._content = content
        self._campaigns: dict[str, Campaign] = {}

    def get(self, campaign_id: str) -> Campaign:
        campaign = self._campaigns.get(campaign_id)
        if campaign is None:
            raise CampaignError("no_campaign", f"unknown campaign '{campaign_id}'")
        return campaign

    def taken_ids(self, campaign_id: str | None) -> list[str]:
        if campaign_id is None:
            return []
        return [hero.definition.id for hero in self.get(campaign_id).heroes]

    def add_hero(self, campaign_id: str | None, hero: Hero) -> tuple[str, Campaign]:
        """Add a hero to the campaign, or start a new campaign when `campaign_id` is None."""
        existing = self.get(campaign_id).heroes if campaign_id is not None else ()
        if len(existing) >= MAX_PARTY:
            raise CampaignError("party_full", f"a party has at most {MAX_PARTY} heroes")
        new_id = campaign_id if campaign_id is not None else secrets.token_hex(4)
        campaign = Campaign(heroes=(*existing, hero))
        self._campaigns[new_id] = campaign
        return new_id, campaign

    def load(self, campaign: Campaign) -> str:
        """Check a campaign file and store it under a new id."""
        if campaign.campaign_version != CAMPAIGN_VERSION:
            msg = f"campaign version '{campaign.campaign_version}' is not '{CAMPAIGN_VERSION}'"
            raise CampaignError("bad_campaign", msg)
        if len(campaign.heroes) > MAX_PARTY:
            raise CampaignError("bad_campaign", f"a party has at most {MAX_PARTY} heroes")
        problems = [
            problem for hero in campaign.heroes for problem in self._content.character_problems(hero.definition)
        ]
        if problems:
            raise CampaignError("bad_campaign", "; ".join(problems))
        campaign_id = secrets.token_hex(4)
        self._campaigns[campaign_id] = campaign
        return campaign_id
