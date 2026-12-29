"""A hero creation session: the step machine, the event log and the DM brain behind one socket."""

import asyncio
from typing import Any

from pydantic import BaseModel, ConfigDict

from dnd.agents.dm.brain import DmBrain, DmError
from dnd.agents.dm.creation_tools import render_step
from dnd.agents.dm.events import EventLog
from dnd.agents.dm.fallback import fallback_say
from dnd.content import Ability, ContentDB
from dnd.engine.creation import (
    Answer,
    CreationDraft,
    IllegalAnswer,
    Step,
    answer,
    back,
    current_step,
    finish,
    recommended_answers,
)
from dnd.engine.heroes import Hero
from dnd.server.campaigns import CampaignRegistry

_SKILL = "creation"


class CreationView(BaseModel):
    """What a client sees: the step, the draft so far, and what the step needs to be complete."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    step: Step
    draft: CreationDraft
    recommended: dict[Ability, int] | None = None
    complete: bool = False
    party_size: int = 0


def _draft_summary(draft: CreationDraft) -> str:
    parts: list[tuple[str, Any]] = [
        ("class", draft.class_id),
        ("subclass", draft.subclass_id),
        ("abilities", draft.abilities),
        ("skills", draft.skills),
        ("expertise", draft.expertise),
        ("equipment", draft.package_id),
        ("cantrips", draft.cantrips),
        ("spells", draft.spells),
        ("features", draft.feature_choices),
        ("name", draft.profile.name if draft.profile else None),
    ]
    shown = [f"{label}: {value}" for label, value in parts if value]
    return "Hero so far: " + ("; ".join(shown) if shown else "nothing yet")


def _describe(reply: Answer) -> str:
    if reply.abilities is not None:
        return f"{reply.kind}: {reply.abilities}"
    if reply.profile is not None:
        return f"{reply.kind}: {reply.profile.name}"
    return f"{reply.kind}: {', '.join(reply.picks)}"


class CreationSession:
    """Implements `CreationPort`. One session builds heroes one after another into one campaign."""

    def __init__(
        self,
        content: ContentDB,
        campaigns: CampaignRegistry,
        brain: DmBrain | None,
        campaign_id: str | None,
    ) -> None:
        self._content = content
        self._campaigns = campaigns
        self._brain = brain
        self.campaign_id = campaign_id
        self.draft = CreationDraft()
        self.events = EventLog()
        self._lock = asyncio.Lock()
        self._added: list[tuple[str, Hero]] = []

    # Port methods.

    def step(self) -> Step:
        return current_step(self._content, self.draft)

    def recommended_scores(self) -> dict[Ability, int] | None:
        if self.step().kind != "abilities" or self.draft.class_id is None:
            return None
        return recommended_answers(self._content, self.draft.class_id)

    def view_text(self) -> str:
        return render_step(self.step()) + "\n\n" + _draft_summary(self.draft)

    # Session methods.

    def view(self) -> CreationView:
        step = self.step()
        party_size = len(self._campaigns.get(self.campaign_id).heroes) if self.campaign_id else 0
        return CreationView(
            step=step,
            draft=self.draft,
            recommended=self.recommended_scores(),
            complete=step.kind == "review",
            party_size=party_size,
        )

    def choose(self, creation_answer: Answer) -> CreationView:
        if creation_answer.kind == "review":
            raise IllegalAnswer("confirm the hero instead of answering the review step")
        self.draft = answer(self._content, self.draft, creation_answer)
        self.events.append("answer", _describe(creation_answer))
        return self.view()

    def back(self) -> CreationView:
        self.draft = back(self.draft)
        self.events.append("note", "the player went back one step")
        return self.view()

    async def say(self, text: str) -> tuple[CreationView, str]:
        """Run one player message through the brain. Messages run one after another."""
        async with self._lock:
            self.events.append("player", text)
            reply: str | None = None
            if self._brain is not None:
                try:
                    reply = await self._brain.say(_SKILL, self, text)
                except DmError:
                    reply = None
            if reply is None:
                reply = fallback_say(self.step())
            self.events.append("dm", reply)
            return self.view(), reply

    def confirm(self) -> tuple[str, Hero]:
        """Finish the draft, add the hero to the campaign and start the next draft."""
        if self.step().kind != "review":
            raise IllegalAnswer("creation is not complete")
        finished = answer(self._content, self.draft, Answer(kind="review"))
        hero = finish(self._content, finished, taken_ids=self._campaigns.taken_ids(self.campaign_id))
        self.campaign_id, _ = self._campaigns.add_hero(self.campaign_id, hero)
        self.draft = CreationDraft(level=self.draft.level)
        self.events.append("note", f"{hero.definition.name} joined the party")
        self._added.append((self.campaign_id, hero))
        return self.campaign_id, hero

    def drain_added(self) -> list[tuple[str, Hero]]:
        """The heroes confirmed since the last call, for example by the brain through a tool."""
        added, self._added = self._added, []
        return added

    def close(self) -> None:
        forget = getattr(self._brain, "forget", None)
        if forget is not None:
            forget(self)
