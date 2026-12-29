import asyncio

import pytest

from dnd.agents.dm.brain import DmError
from dnd.agents.dm.creation_tools import CreationPort, answer_step, confirm_hero
from dnd.agents.dm.fallback import fallback_say
from dnd.content import default_content
from dnd.engine.creation import Answer, IllegalAnswer
from dnd.server.campaigns import CampaignError, CampaignRegistry
from dnd.server.creation import CreationSession
from tests.dnd.engine.creation_helpers import first_legal_answer

CONTENT = default_content()
BRAIN_REPLY = "The DM speaks."


class ToolBrain:
    """A brain that answers the first option of the current step through the tool functions."""

    def __init__(self) -> None:
        self.forgotten: list[CreationPort] = []

    async def say(self, skill: str, port: CreationPort, text: str) -> str:
        answer_step(port, picks=[1])
        return BRAIN_REPLY

    def forget(self, port: CreationPort) -> None:
        self.forgotten.append(port)


class FailingBrain:
    async def say(self, skill: str, port: CreationPort, text: str) -> str:
        raise DmError("down")


def make_session(brain: object | None = None, campaign_id: str | None = None) -> CreationSession:
    campaigns = CampaignRegistry(CONTENT)
    return CreationSession(CONTENT, campaigns, brain, campaign_id)  # type: ignore[arg-type]


def walk_to_review(session: CreationSession) -> None:
    session.choose(Answer(kind="class", picks=("fighter",)))
    while not session.view().complete:
        session.choose(first_legal_answer(CONTENT, session.draft))


def test_view_starts_on_class_step() -> None:
    view = make_session().view()
    assert view.step.kind == "class"
    assert (view.complete, view.recommended, view.party_size) == (False, None, 0)


def test_choose_advances_and_back_returns() -> None:
    session = make_session()
    view = session.choose(Answer(kind="class", picks=("fighter",)))
    assert view.step.kind == "abilities"
    assert session.back().step.kind == "class"


def test_choose_refuses_a_review_answer() -> None:
    session = make_session()
    walk_to_review(session)
    with pytest.raises(IllegalAnswer):
        session.choose(Answer(kind="review"))
    assert session.view().complete


@pytest.mark.asyncio
async def test_say_runs_the_brain_and_returns_the_new_view() -> None:
    session = make_session(ToolBrain())
    view, reply = await session.say("a sturdy soldier")
    assert reply == BRAIN_REPLY
    assert view.step.kind == "abilities"


@pytest.mark.asyncio
async def test_say_without_brain_returns_fixed_text() -> None:
    session = make_session(None)
    view, reply = await session.say("hello")
    assert reply == fallback_say(view.step)
    assert view.step.kind == "class"


@pytest.mark.asyncio
async def test_say_survives_dm_error() -> None:
    session = make_session(FailingBrain())
    view, reply = await session.say("hello")
    assert reply == fallback_say(view.step)


@pytest.mark.asyncio
async def test_messages_run_one_at_a_time() -> None:
    started: list[str] = []
    gate = asyncio.Event()

    class SlowBrain:
        async def say(self, skill: str, port: CreationPort, text: str) -> str:
            started.append(text)
            if text == "first":
                await gate.wait()
            return BRAIN_REPLY

    session = make_session(SlowBrain())
    first = asyncio.create_task(session.say("first"))
    second = asyncio.create_task(session.say("second"))
    for _ in range(5):
        await asyncio.sleep(0)
    assert started == ["first"]
    gate.set()
    await asyncio.gather(first, second)
    assert started == ["first", "second"]


@pytest.mark.asyncio
async def test_events_are_logged_in_order() -> None:
    session = make_session(ToolBrain())
    await session.say("a soldier")
    kinds = [event.kind for event in session.events.events()]
    assert kinds == ["player", "answer", "dm"]
    assert session.events.events()[0].text == "a soldier"


def test_confirm_requires_complete_draft() -> None:
    session = make_session()
    with pytest.raises(IllegalAnswer):
        session.confirm()


def test_two_heroes_get_distinct_ids_in_one_campaign() -> None:
    session = make_session()
    walk_to_review(session)
    campaign_id, first = session.confirm()
    walk_to_review(session)
    same_id, second = session.confirm()
    assert same_id == campaign_id
    assert (first.definition.id, second.definition.id) == ("hero_aria_vale", "hero_aria_vale_2")
    assert session.view().party_size == 2


def test_confirm_resets_draft() -> None:
    session = make_session()
    walk_to_review(session)
    session.confirm()
    assert session.view().step.kind == "class"
    assert session.draft.trail == ()


def test_full_party_keeps_the_draft() -> None:
    session = make_session()
    for _ in range(4):
        walk_to_review(session)
        session.confirm()
    walk_to_review(session)
    with pytest.raises(CampaignError) as raised:
        session.confirm()
    assert raised.value.code == "party_full"
    assert session.view().complete


@pytest.mark.asyncio
async def test_tool_confirm_is_reported_once() -> None:
    session = make_session()
    walk_to_review(session)
    assert "joined" in confirm_hero(session)
    added = session.drain_added()
    assert [hero.definition.id for _, hero in added] == ["hero_aria_vale"]
    assert session.drain_added() == []


def test_abilities_step_offers_recommended() -> None:
    session = make_session()
    view = session.choose(Answer(kind="class", picks=("fighter",)))
    assert view.recommended is not None
    assert sorted(view.recommended.values()) == [8, 10, 12, 13, 14, 15]
    assert session.choose(Answer(kind="abilities", abilities=view.recommended)).recommended is None


def test_close_forgets_the_agent() -> None:
    brain = ToolBrain()
    session = make_session(brain)
    session.close()
    assert brain.forgotten == [session]
