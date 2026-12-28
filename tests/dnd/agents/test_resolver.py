import asyncio
from collections.abc import Callable

import pytest

from dnd.agents.resolver import (
    Ask,
    FallbackResolver,
    KeywordTextResolver,
    Matched,
    NoOptionsError,
    Resolution,
    ResolverError,
    choice_in_options,
    fallback_question,
)
from dnd.engine import party_view
from dnd.engine.choices import (
    AttackChoice,
    AttackOption,
    Choice,
    MoveChoice,
    MoveOption,
    PendingChoice,
    SimpleChoice,
    SimpleOption,
    UseChoice,
    UseOption,
)
from dnd.engine.events import Event
from dnd.engine.geometry import distance_ft
from dnd.engine.state import GameState
from dnd.engine.view import PartyView

Arena = Callable[..., tuple[GameState, list[Event]]]

ROWS = ["############", "#..........#", "#..........#", "#..........#", "############"]
HERO_FIRST = [20, 1, 1]
PACK = [
    ("a", "hero", "character", "aria", (1, 1)),
    ("b", "wolf_1", "monster", "wolf", (6, 3)),
    ("b", "wolf_2", "monster", "wolf", (2, 2)),
]
ADJACENT_PACK = [
    ("a", "hero", "character", "aria", (2, 2)),
    ("b", "wolf_1", "monster", "wolf", (3, 2)),
    ("b", "wolf_2", "monster", "wolf", (1, 2)),
]
DUEL = [("a", "hero", "character", "aria", (1, 1)), ("b", "wolf", "monster", "wolf", (6, 3))]
ADJACENT = [("a", "hero", "character", "aria", (1, 1)), ("b", "wolf", "monster", "wolf", (2, 1))]

SAMPLE = PendingChoice(
    actor="hero",
    kind="turn",
    options=[
        MoveOption(label="Move", reachable={"1,1": 0, "2,1": 5}),
        AttackOption(label="Attack with sword", attack="sword", targets=["wolf_1"]),
        UseOption(label="Healing potion", cost="action", action="potion", targets=["hero"]),
        SimpleOption(type="dash", label="Dash", cost="action"),
    ],
)


def _setup(arena: Arena, members: list) -> tuple[PartyView, PendingChoice]:  # type: ignore[type-arg]
    state, _ = arena(ROWS, members, forced_rolls=HERO_FIRST)
    assert state.pending is not None
    return party_view(state, state.creatures[state.pending.actor].party), state.pending


@pytest.mark.parametrize(
    ("choice", "expected"),
    [
        (AttackChoice(attack="sword", target="wolf_1"), True),
        (AttackChoice(attack="sword", target="wolf_9"), False),
        (MoveChoice(to=(2, 1)), True),
        (MoveChoice(to=(9, 9)), False),
        (SimpleChoice(type="dash"), True),
        (SimpleChoice(type="dodge"), False),
        (UseChoice(action="potion", target="hero"), True),
        (UseChoice(action="potion", target="wolf_1"), False),
    ],
)
def test_choice_in_options(choice: Choice, expected: bool) -> None:
    assert choice_in_options(SAMPLE, choice) is expected


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("members", "text", "target"),
    [
        (ADJACENT_PACK, "attack wolf 2", "wolf_2"),
        (ADJACENT_PACK, "I hit Wolf 1 please", "wolf_1"),
        (ADJACENT, "attack the wolf", "wolf"),
    ],
)
async def test_keyword_resolver_attack(arena: Arena, members: list, text: str, target: str) -> None:  # type: ignore[type-arg]
    view, pending = _setup(arena, members)
    result = await KeywordTextResolver().resolve(view, pending, text)
    assert isinstance(result, Matched)
    assert isinstance(result.choice, AttackChoice)
    assert result.choice.target == target
    first = next(option for option in pending.options if isinstance(option, AttackOption))
    assert result.choice.attack == first.attack


@pytest.mark.asyncio
@pytest.mark.parametrize(("text", "expected"), [("dash", "dash"), ("end turn", "end_turn")])
async def test_keyword_resolver_simple(arena: Arena, text: str, expected: str) -> None:
    view, pending = _setup(arena, DUEL)
    result = await KeywordTextResolver().resolve(view, pending, text)
    assert result == Matched(choice=SimpleChoice(type=expected))  # type: ignore[arg-type]


@pytest.mark.asyncio
async def test_bare_attack_with_two_targets_asks(arena: Arena) -> None:
    view, pending = _setup(arena, ADJACENT_PACK)
    result = await KeywordTextResolver().resolve(view, pending, "attack")
    assert isinstance(result, Ask)
    targets = {answer.choice.target for answer in result.question.answers if isinstance(answer.choice, AttackChoice)}
    assert targets == {"wolf_1", "wolf_2"}


@pytest.mark.asyncio
async def test_bare_creature_name_with_two_matches_asks(arena: Arena) -> None:
    view, pending = _setup(arena, ADJACENT_PACK)
    result = await KeywordTextResolver().resolve(view, pending, "attack wolf")
    assert isinstance(result, Ask)
    assert len(result.question.answers) == 2


@pytest.mark.asyncio
async def test_move_next_to_wolf(arena: Arena) -> None:
    view, pending = _setup(arena, PACK)
    result = await KeywordTextResolver().resolve(view, pending, "move next to wolf 1")
    assert isinstance(result, Matched)
    assert isinstance(result.choice, MoveChoice)
    assert choice_in_options(pending, result.choice)
    wolf = next(creature for creature in view.creatures if creature.id == "wolf_1")
    assert distance_ft(result.choice.to, wolf.position) == 5


@pytest.mark.asyncio
async def test_unknown_text_asks_with_legal_answers(arena: Arena) -> None:
    view, pending = _setup(arena, PACK)
    result = await KeywordTextResolver().resolve(view, pending, "hug the moon")
    assert isinstance(result, Ask)
    assert 1 <= len(result.question.answers) <= 3
    assert all(choice_in_options(pending, answer.choice) for answer in result.question.answers)


def test_fallback_question_prefers_non_moves() -> None:
    result = fallback_question(PartyView.model_construct(creatures=[]), SAMPLE)
    assert [answer.choice for answer in result.question.answers] == [
        AttackChoice(attack="sword", target="wolf_1"),
        UseChoice(action="potion", target="hero"),
        SimpleChoice(type="dash"),
    ]


def test_fallback_question_with_only_moves_offers_a_move() -> None:
    moves_only = PendingChoice(
        actor="hero", kind="turn", options=[MoveOption(label="Move", reachable={"2,1": 5, "3,1": 10})]
    )
    result = fallback_question(PartyView.model_construct(creatures=[]), moves_only)
    assert [answer.choice for answer in result.question.answers] == [MoveChoice(to=(2, 1))]
    assert choice_in_options(moves_only, result.question.answers[0].choice)


def test_fallback_question_with_nothing_to_offer_raises() -> None:
    empty = PendingChoice(actor="hero", kind="turn", options=[MoveOption(label="Move", reachable={})])
    with pytest.raises(NoOptionsError, match="no option"):
        fallback_question(PartyView.model_construct(creatures=[]), empty)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("members", "text"),
    [
        (
            [
                ("a", "hero", "character", "aria", (1, 1)),
                ("b", "wolf_1", "monster", "wolf", (2, 1)),
                ("b", "wolf_2", "monster", "wolf", (9, 3)),
            ],
            "attack wolf 2",
        ),
        (ADJACENT, "attack aria"),
    ],
)
async def test_naming_an_illegal_target_asks(arena: Arena, members: list, text: str) -> None:  # type: ignore[type-arg]
    view, pending = _setup(arena, members)
    result = await KeywordTextResolver().resolve(view, pending, text)
    assert isinstance(result, Ask)
    assert all(choice_in_options(pending, answer.choice) for answer in result.question.answers)


@pytest.mark.asyncio
async def test_use_option_with_no_keywords_never_matches() -> None:
    pending = PendingChoice(
        actor="hero", kind="turn", options=[UseOption(label="The", cost="action", action="x", targets=["hero"])]
    )
    result = await KeywordTextResolver().resolve(PartyView.model_construct(creatures=[]), pending, "anything at all")
    assert isinstance(result, Ask)


TIMEOUT_S = 0.05
SLOW_S = 1.0


class _FailingResolver:
    def __init__(self, error: Exception) -> None:
        self._error = error

    async def resolve(self, view: PartyView, pending: PendingChoice, text: str) -> Resolution:
        raise self._error


class _SlowResolver:
    async def resolve(self, view: PartyView, pending: PendingChoice, text: str) -> Resolution:
        await asyncio.sleep(SLOW_S)
        return Matched(choice=SimpleChoice(type="dodge"))


@pytest.mark.asyncio
@pytest.mark.parametrize("error", [ResolverError("bad reply"), RuntimeError("boom")])
async def test_fallback_uses_keywords_on_error(arena: Arena, error: Exception) -> None:
    view, pending = _setup(arena, DUEL)
    resolver = FallbackResolver(_FailingResolver(error), KeywordTextResolver(), timeout_s=TIMEOUT_S)
    assert await resolver.resolve(view, pending, "dash") == Matched(choice=SimpleChoice(type="dash"))


@pytest.mark.asyncio
async def test_fallback_on_timeout(arena: Arena) -> None:
    view, pending = _setup(arena, DUEL)
    resolver = FallbackResolver(_SlowResolver(), KeywordTextResolver(), timeout_s=TIMEOUT_S)
    assert await resolver.resolve(view, pending, "dash") == Matched(choice=SimpleChoice(type="dash"))


@pytest.mark.asyncio
async def test_fallback_errors_propagate(arena: Arena) -> None:
    view, pending = _setup(arena, DUEL)
    resolver = FallbackResolver(_FailingResolver(ResolverError("a")), _FailingResolver(ValueError("b")))
    with pytest.raises(ValueError, match="b"):
        await resolver.resolve(view, pending, "dash")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text",
    [
        "attack the wolf, then end turn",
        "don't end my turn",
        "do not end the turn",
        "turn around and run to the end",
        "dash and end turn",
        "I don't want to end turn",
        "I can't end turn",
        "we cannot end the turn",
    ],
)
async def test_compound_or_negated_end_turn_asks(arena: Arena, text: str) -> None:
    view, pending = _setup(arena, DUEL)
    result = await KeywordTextResolver().resolve(view, pending, text)
    assert isinstance(result, Ask)
    assert all(choice_in_options(pending, answer.choice) for answer in result.question.answers)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("members", "text"),
    [
        (ADJACENT, "don't attack the wolf"),
        (ADJACENT, "never hit the wolf"),
        (ADJACENT, "I do not want to strike the wolf"),
        (ADJACENT, "I can't attack the wolf"),
        (PACK, "do not move to wolf 1"),
        (PACK, "don't wanna walk to wolf 1"),
    ],
)
async def test_negated_attack_or_move_asks(arena: Arena, members: list, text: str) -> None:  # type: ignore[type-arg]
    view, pending = _setup(arena, members)
    result = await KeywordTextResolver().resolve(view, pending, text)
    assert isinstance(result, Ask)


@pytest.mark.asyncio
@pytest.mark.parametrize(("text", "expected"), [("end my turn", "end_turn"), ("let's dash!", "dash")])
async def test_simple_phrase_with_filler_matches(arena: Arena, text: str, expected: str) -> None:
    view, pending = _setup(arena, DUEL)
    result = await KeywordTextResolver().resolve(view, pending, text)
    assert result == Matched(choice=SimpleChoice(type=expected))  # type: ignore[arg-type]


@pytest.mark.asyncio
async def test_named_targets_listed_last_are_kept(arena: Arena) -> None:
    wolves = [f"wolf_{index}" for index in range(1, 7)]
    members = [("a", "hero", "character", "aria", (1, 1))] + [
        ("b", wolf, "monster", "wolf", (2 + index, 3)) for index, wolf in enumerate(wolves)
    ]
    state, _ = arena(ROWS, members)
    view = party_view(state, "a", debug=True)
    pending = PendingChoice(
        actor="hero", kind="turn", options=[AttackOption(label="Bite", attack="bite", targets=wolves)]
    )
    result = await KeywordTextResolver().resolve(view, pending, "attack wolf 5 or wolf 6")
    assert isinstance(result, Ask)
    assert [answer.choice for answer in result.question.answers] == [
        AttackChoice(attack="bite", target="wolf_5"),
        AttackChoice(attack="bite", target="wolf_6"),
    ]
