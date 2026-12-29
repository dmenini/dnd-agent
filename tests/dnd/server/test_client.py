import pytest

from dnd.agents import TurnPlan
from dnd.content import default_content
from dnd.engine.choices import (
    AimChoice,
    AimOption,
    AttackChoice,
    AttackOption,
    CastChoice,
    CastOption,
    Choice,
    MoveChoice,
    MoveOption,
    OpportunityAttackChoice,
    OpportunityAttackOption,
    Option,
    PendingChoice,
    SimpleChoice,
    SimpleOption,
    UseChoice,
    UseOption,
)
from dnd.engine.creation import Answer
from dnd.engine.events import TurnStarted
from dnd.engine.heroes import Campaign
from dnd.server.campaigns import CampaignRegistry
from dnd.server.client import build_choice, creation_message, option_lines, render_message
from dnd.server.creation import CreationSession, CreationView
from dnd.server.protocol import (
    CampaignLoaded,
    CampaignSaved,
    ClientMessage,
    CreationAnswerMessage,
    CreationBack,
    CreationConfirm,
    CreationReply,
    CreationSay,
    CreationState,
    Error,
    Events,
    EventsEntry,
    HeroAdded,
    Log,
    Narration,
    NarrationEntry,
    NpcPlan,
    Prompt,
    SayEntry,
)
from tests.dnd.engine.creation_helpers import first_legal_answer
from tests.dnd.server.hero_helpers import make_hero

CONTENT = default_content()
NAMES = {"hero": "Aldric", "wolf1": "Wolf", "wolf2": "Dire Wolf"}

ATTACK = AttackOption(label="Attack (longsword)", attack="longsword", targets=["wolf1", "wolf2"])
SINGLE_ATTACK = AttackOption(label="Attack (longsword)", attack="longsword", targets=["wolf1"])
USE = UseOption(label="Use (second wind)", cost="bonus_action", action="second_wind", targets=["hero"])
MOVE = MoveOption(label="Move", reachable={"3,3": 5})
SIMPLE = SimpleOption(type="dodge", label="Dodge", cost="action")
OPPORTUNITY = OpportunityAttackOption(label="Opportunity attack", attack="longsword", target="wolf1")


@pytest.mark.parametrize(
    ("option", "answer", "expected"),
    [
        (ATTACK, "2", AttackChoice(attack="longsword", target="wolf2")),
        (SINGLE_ATTACK, "", AttackChoice(attack="longsword", target="wolf1")),
        (USE, "", UseChoice(action="second_wind", target="hero")),
        (OPPORTUNITY, "", OpportunityAttackChoice(attack="longsword", target="wolf1")),
        (MOVE, "5,4", MoveChoice(to=(5, 4))),
        (MOVE, "3,3 4,3 5,4", MoveChoice(to=(5, 4), via=[(3, 3), (4, 3)])),
        (SIMPLE, "", SimpleChoice(type="dodge")),
    ],
)
def test_build_choice(option: Option, answer: str, expected: Choice) -> None:
    assert build_choice(option, answer) == expected


@pytest.mark.parametrize(
    ("option", "answer"),
    [(ATTACK, "x"), (ATTACK, "9"), (ATTACK, "0"), (ATTACK, ""), (MOVE, "3"), (MOVE, "x,y"), (MOVE, ""), (SIMPLE, "1")],
)
def test_build_choice_rejects(option: Option, answer: str) -> None:
    with pytest.raises(ValueError, match=r"."):
        build_choice(option, answer)


def test_option_lines_number_options_and_name_targets() -> None:
    pending = PendingChoice(actor="hero", kind="turn", options=[ATTACK, SIMPLE])
    lines = option_lines(pending, NAMES)
    assert lines[0] == "1. Attack (longsword) -> 1) Wolf 2) Dire Wolf"
    assert lines[1] == "2. Dodge"


def test_render_events_uses_describe_event() -> None:
    lines = render_message(Events(events=[TurnStarted(actor="hero", round=2)]), NAMES)
    assert lines == ["== Round 2: Aldric's turn =="]


def test_render_log_entries() -> None:
    log = Log(
        entries=[
            EventsEntry(events=[TurnStarted(actor="wolf1", round=1)]),
            NarrationEntry(actor="wolf1", text="It snarls."),
            SayEntry(text="hello"),
            SayEntry(text="too early", ignored=True),
        ]
    )
    assert render_message(log, NAMES) == [
        "== Round 1: Wolf's turn ==",
        "  » It snarls.",
        "  you: hello",
        "  you: too early (not your turn yet)",
    ]


def test_render_narration() -> None:
    assert render_message(Narration(actor="wolf1", text="Growl"), NAMES) == ["  » Growl"]


def test_render_npc_plan() -> None:
    plan = NpcPlan(actor="wolf1", plan=TurnPlan(steps=[], narration="It circles."), latency_s=1.25)
    assert render_message(plan, NAMES) == ["  plan Wolf (1.2s): It circles."]


def test_render_error() -> None:
    assert render_message(Error(code="not_your_turn", message="wait"), NAMES) == ["! not_your_turn: wait"]


def test_render_prompt() -> None:
    pending = PendingChoice(actor="hero", kind="turn", options=[SIMPLE])
    assert render_message(Prompt(prompt_id=1, pending=pending), NAMES) == ["Aldric:", "1. Dodge"]


CAST_CREATURES = CastOption(
    label="Cast Magic Missile",
    cost="action",
    spell="magic_missile",
    level=1,
    slots=[1, 2],
    target="creatures",
    targets=["wolf1", "wolf2"],
    range_ft=120,
)
CAST_CANTRIP = CastOption(
    label="Cast Fire Bolt",
    cost="action",
    spell="fire_bolt",
    level=0,
    target="creature",
    targets=["wolf1", "wolf2"],
    range_ft=120,
)
CAST_SELF = CastOption(
    label="Cast Shield", cost="reaction", spell="shield", level=1, slots=[1], target="self", range_ft=0
)
AIM = AimOption(
    label="Aim Shatter",
    name="Shatter",
    cost="action",
    spell="shatter",
    slot=2,
    template=[(0, 0)],
    aims={"5,4": []},
    sculpt_max=2,
)


@pytest.mark.parametrize(
    ("option", "answer", "expected"),
    [
        (CAST_CREATURES, "2 1 1 2", CastChoice(spell="magic_missile", slot=2, targets=["wolf1", "wolf1", "wolf2"])),
        (CAST_CREATURES, "1 2", CastChoice(spell="magic_missile", slot=1, targets=["wolf2"])),
        (CAST_CANTRIP, "2", CastChoice(spell="fire_bolt", targets=["wolf2"])),
        (CAST_SELF, "", CastChoice(spell="shield", slot=1)),
        (CAST_SELF, "1", CastChoice(spell="shield", slot=1)),
    ],
)
def test_build_cast_choice_from_answer(option: Option, answer: str, expected: Choice) -> None:
    assert build_choice(option, answer) == expected


CAST_CURE = CastOption(
    label="Cast Lesser Restoration",
    cost="action",
    spell="lesser_restoration",
    level=2,
    slots=[2],
    target="creature",
    targets=["hero", "wolf1"],
    range_ft=5,
    cures={"hero": ["paralyzed", "poisoned"], "wolf1": ["poisoned"]},
    effect="cure",
)


@pytest.mark.parametrize(
    ("answer", "expected"),
    [
        ("2 1 poisoned", CastChoice(spell="lesser_restoration", slot=2, targets=["hero"], condition="poisoned")),
        ("2 2 poisoned", CastChoice(spell="lesser_restoration", slot=2, targets=["wolf1"], condition="poisoned")),
    ],
)
def test_client_builds_a_cure_choice(answer: str, expected: Choice) -> None:
    assert build_choice(CAST_CURE, answer) == expected
    assert (
        "cures: Aldric: paralyzed, poisoned; Wolf: poisoned"
        in option_lines(PendingChoice(actor="hero", kind="turn", options=[CAST_CURE]), NAMES)[0]
    )


@pytest.mark.parametrize(
    ("option", "answer"),
    [(CAST_CREATURES, "x 1"), (CAST_CREATURES, "1"), (CAST_CREATURES, "1 9"), (CAST_CANTRIP, ""), (CAST_CANTRIP, "x")],
)
def test_build_cast_rejects(option: Option, answer: str) -> None:
    with pytest.raises(ValueError, match=r"."):
        build_choice(option, answer)


@pytest.mark.parametrize(
    ("answer", "expected"),
    [
        ("5,4", AimChoice(at=(5, 4))),
        ("5,4 aria", AimChoice(at=(5, 4), sculpt=["aria"])),
        ("5,4 aria,bram", AimChoice(at=(5, 4), sculpt=["aria", "bram"])),
    ],
)
def test_build_aim_choice_from_answer(answer: str, expected: Choice) -> None:
    assert build_choice(AIM, answer) == expected


@pytest.mark.parametrize("answer", ["", "5", "x,y", "5,4 aria bram"])
def test_build_aim_rejects(answer: str) -> None:
    with pytest.raises(ValueError, match=r"."):
        build_choice(AIM, answer)


def test_option_lines_describe_the_aim_step() -> None:
    pending = PendingChoice(
        actor="hero", kind="aim", options=[AIM, SimpleOption(type="cancel", label="Cancel", cost="free")]
    )
    lines = option_lines(pending, NAMES)
    assert "shatter" in lines[0]
    assert "slot 2" in lines[0]
    assert "sculpt up to 2" in lines[0]
    assert lines[1] == "2. Cancel"


BONUS_ATTACK = AttackOption(label="Attack (greataxe)", cost="bonus_action", attack="greataxe", targets=["wolf1"])


@pytest.mark.parametrize(
    ("option", "answer", "expected"),
    [
        (BONUS_ATTACK, "", AttackChoice(attack="greataxe", target="wolf1", bonus=True)),
        (ATTACK, "2", AttackChoice(attack="longsword", target="wolf2")),
    ],
    ids=["bonus", "second target"],
)
def test_client_attack_answer(option: Option, answer: str, expected: Choice) -> None:
    assert build_choice(option, answer) == expected


def test_render_creation_messages() -> None:
    session = CreationSession(CONTENT, CampaignRegistry(CONTENT), None, None)
    state = render_message(CreationState(view=session.view()), NAMES)
    assert state[0] == "Step: class"
    assert any(line.startswith("1. ") for line in state)
    assert render_message(CreationReply(text="Welcome."), NAMES) == ["  DM: Welcome."]
    hero = make_hero("Aria")
    assert render_message(HeroAdded(campaign_id="abc", hero=hero), NAMES) == ["+ Aria joined campaign abc"]
    assert render_message(CampaignLoaded(campaign_id="abc"), NAMES) == ["campaign abc loaded"]
    saved = render_message(CampaignSaved(campaign_id="abc", campaign=Campaign(heroes=(hero,))), NAMES)
    assert saved == ["campaign abc saved (1 hero)"]


def _step_at(kind: str) -> CreationView:
    session = CreationSession(CONTENT, CampaignRegistry(CONTENT), None, None)
    session.choose(Answer(kind="class", picks=("rogue",)))
    while session.view().step.kind != kind:
        session.choose(first_legal_answer(CONTENT, session.draft))
    return session.view()


@pytest.mark.parametrize(
    ("kind", "line", "expected"),
    [
        ("skills", "1 3 4 5", None),
        ("skills", "hello there", CreationSay(text="hello there")),
        ("skills", "back", CreationBack()),
        ("review", "1", CreationConfirm()),
        ("skills", "  ", None),
    ],
)
def test_creation_line_parsing(kind: str, line: str, expected: ClientMessage | None) -> None:
    view = _step_at(kind)
    message = creation_message(view, line)
    if kind == "skills" and line.startswith("1 3"):
        assert isinstance(message, CreationAnswerMessage)
        picks = [option.id for option in view.step.options]
        assert message.answer == Answer(kind="skills", picks=(picks[0], picks[2], picks[3], picks[4]))
    else:
        assert message == expected


def test_creation_line_for_class_and_scores() -> None:
    class_view = CreationSession(CONTENT, CampaignRegistry(CONTENT), None, None).view()
    message = creation_message(class_view, "2")
    assert message == CreationAnswerMessage(answer=Answer(kind="class", picks=(class_view.step.options[1].id,)))
    scores = creation_message(_step_at("abilities"), "r")
    assert isinstance(scores, CreationAnswerMessage)
    assert scores.answer.abilities is not None


def test_creation_line_with_a_number_out_of_range_is_say() -> None:
    assert creation_message(_step_at("skills"), "1 99") == CreationSay(text="1 99")
