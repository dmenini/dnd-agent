import asyncio
from collections.abc import Callable

import pytest

from dnd.agents.npc import _match
from dnd.agents.plan import SimpleStep
from dnd.agents.resolver import (
    AIM_QUESTION,
    SPELL_QUESTION,
    Answer,
    Ask,
    FallbackResolver,
    KeywordTextResolver,
    Matched,
    NoOptionsError,
    Question,
    Resolution,
    ResolverError,
    choice_in_options,
    fallback_question,
)
from dnd.engine import apply, party_view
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
    PendingChoice,
    SimpleChoice,
    SimpleOption,
    SummonAttackChoice,
    UseChoice,
    UseOption,
)
from dnd.engine.events import Event
from dnd.engine.geometry import distance_ft
from dnd.engine.state import GameState
from dnd.engine.view import PartyView
from tests.dnd.conftest import SPELL_ID, Summoner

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


BONUS_ONLY = PendingChoice(
    actor="hero",
    kind="turn",
    options=[AttackOption(label="Greataxe", cost="bonus_action", attack="greataxe", targets=["wolf"])],
)


@pytest.mark.parametrize(
    ("choice", "expected"),
    [
        (AttackChoice(attack="greataxe", target="wolf", bonus=True), True),
        (AttackChoice(attack="greataxe", target="wolf"), False),
    ],
)
def test_choice_in_options_checks_attack_cost(choice: Choice, expected: bool) -> None:
    assert choice_in_options(BONUS_ONLY, choice) is expected


CASTS = PendingChoice(
    actor="wren",
    kind="turn",
    options=[
        CastOption(
            label="Cast Fire Bolt",
            cost="action",
            spell="fire_bolt",
            level=0,
            target="creature",
            targets=["wolf_1"],
            range_ft=120,
        ),
        CastOption(
            label="Cast Magic Missile",
            cost="action",
            spell="magic_missile",
            level=1,
            slots=[1],
            target="creatures",
            targets=["wolf_1", "wolf_2"],
            count={1: 3},
            range_ft=120,
        ),
    ],
)
AIM = PendingChoice(
    actor="wren",
    kind="aim",
    options=[
        AimOption(
            label="Aim Shatter", name="Shatter", cost="action", spell="shatter", slot=2, aims={"3,3": []}, sculpt_max=0
        ),
        SimpleOption(type="cancel", label="Cancel", cost="free"),
    ],
)


@pytest.mark.parametrize(
    ("pending", "choice", "expected"),
    [
        (CASTS, CastChoice(spell="fire_bolt", targets=["wolf_1"]), True),
        (CASTS, CastChoice(spell="fire_bolt", targets=["wolf_2"]), False),
        (CASTS, CastChoice(spell="fire_bolt", slot=1, targets=["wolf_1"]), False),
        (CASTS, CastChoice(spell="magic_missile", slot=1, targets=["wolf_1", "wolf_1", "wolf_2"]), True),
        (CASTS, CastChoice(spell="magic_missile", slot=1, targets=["wolf_1"]), False),
        (CASTS, CastChoice(spell="shatter", slot=2), False),
        (CASTS, AimChoice(at=(3, 3)), False),
        (AIM, AimChoice(at=(3, 3)), True),
        (AIM, AimChoice(at=(4, 4)), False),
        (AIM, AimChoice(at=(3, 3), sculpt=["aria"]), False),
        (AIM, SimpleChoice(type="cancel"), True),
        (AIM, CastChoice(spell="shatter", slot=2), False),
    ],
)
def test_choice_in_options_with_spells(pending: PendingChoice, choice: Choice, expected: bool) -> None:
    assert choice_in_options(pending, choice) is expected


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


WREN_PACK = [
    ("a", "wren", "character", "wren", (1, 2)),
    ("b", "wolf_1", "monster", "wolf", (6, 2)),
    ("b", "wolf_2", "monster", "wolf", (6, 3)),
]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("text", "first"),
    [
        ("cast fire bolt at wolf 1", CastChoice(spell="fire_bolt", targets=["wolf_1"])),
        ("magic missile on wolf 2", CastChoice(spell="magic_missile", slot=1, targets=["wolf_2"] * 3)),
        ("cast a spell at wolf 2", CastChoice(spell="fire_bolt", targets=["wolf_2"])),
        ("end turn and cast shatter", None),
        ("cast burning hands", None),
    ],
)
async def test_spell_text_asks_with_legal_answers(arena: Arena, text: str, first: CastChoice | None) -> None:
    view, pending = _setup(arena, WREN_PACK)
    result = await KeywordTextResolver().resolve(view, pending, text)
    assert isinstance(result, Ask)
    assert result.question.text == SPELL_QUESTION
    choices = [answer.choice for answer in result.question.answers]
    assert choices
    assert all(choice_in_options(pending, choice) for choice in choices)
    if first is None:
        assert not any(isinstance(choice, CastChoice) for choice in choices)
    else:
        assert choices[0] == first


@pytest.mark.asyncio
@pytest.mark.parametrize("text", ["cancel", "aim at 3,3", "hello"])
async def test_aim_step_asks_with_cancel(text: str) -> None:
    result = await KeywordTextResolver().resolve(PartyView.model_construct(creatures=[]), AIM, text)
    assert result == Ask(
        question=Question(text=AIM_QUESTION, answers=[Answer(label="Cancel", choice=SimpleChoice(type="cancel"))])
    )


GREATAXE_TURN = PendingChoice(
    actor="hero",
    kind="turn",
    options=[
        AttackOption(label="Greataxe", attack="greataxe", targets=["wolf"]),
        AttackOption(label="Greataxe", cost="bonus_action", attack="greataxe", targets=["wolf"]),
    ],
)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("text", "bonus"),
    [("attack the wolf", False), ("attack the wolf with a bonus attack", True)],
)
async def test_keyword_resolver_picks_action_or_bonus(arena: Arena, text: str, bonus: bool) -> None:
    view, _ = _setup(arena, DUEL)
    result = await KeywordTextResolver().resolve(view, GREATAXE_TURN, text)
    assert result == Matched(choice=AttackChoice(attack="greataxe", target="wolf", bonus=bonus))


RECKLESS_TURN = PendingChoice(
    actor="hero",
    kind="turn",
    options=[
        UseOption(label="Reckless Attack", cost="free", action="reckless_attack", targets=["hero"]),
        AttackOption(label="Greataxe", attack="greataxe", targets=["wolf"]),
    ],
)


@pytest.mark.asyncio
@pytest.mark.parametrize("text", ["reckless attack", "reckless attack on the wolf", "recklessly attack the wolf"])
async def test_keyword_resolver_prefers_a_named_ability_over_the_attack_verb(arena: Arena, text: str) -> None:
    view, _ = _setup(arena, DUEL)
    result = await KeywordTextResolver().resolve(view, RECKLESS_TURN, text)
    assert result == Matched(choice=UseChoice(action="reckless_attack", target="hero"))


RAGE_TURN = PendingChoice(
    actor="hero",
    kind="turn",
    options=[
        UseOption(label="Rage", cost="bonus_action", action="rage", targets=["hero"]),
        AttackOption(label="Greataxe", attack="greataxe", targets=["wolf"]),
    ],
)


@pytest.mark.asyncio
async def test_keyword_resolver_keeps_the_attack_when_a_costed_ability_is_also_named(arena: Arena) -> None:
    view, _ = _setup(arena, DUEL)
    result = await KeywordTextResolver().resolve(view, RAGE_TURN, "rage and attack the wolf")
    assert result == Matched(choice=AttackChoice(attack="greataxe", target="wolf"))


TWO_WOLF_TURN = PendingChoice(
    actor="hero",
    kind="turn",
    options=[
        AttackOption(label="Greataxe", attack="greataxe", targets=["wolf_1", "wolf_2"]),
        AttackOption(label="Greataxe", cost="bonus_action", attack="greataxe", targets=["wolf_1", "wolf_2"]),
    ],
)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("text", "bonus"),
    [("attack", False), ("bonus attack", True)],
)
async def test_ambiguous_target_question_keeps_bonus(arena: Arena, text: str, bonus: bool) -> None:
    view, _ = _setup(arena, ADJACENT_PACK)
    result = await KeywordTextResolver().resolve(view, TWO_WOLF_TURN, text)
    assert isinstance(result, Ask)
    assert [answer.choice for answer in result.question.answers] == [
        AttackChoice(attack="greataxe", target=target, bonus=bonus) for target in ["wolf_1", "wolf_2"]
    ]


REED_ROWS = ["############", "#..........#", "#,,........#", "#..........#", "############"]
KESTREL_IN_REEDS = [("a", "kestrel", "character", "kestrel", (1, 2)), ("b", "wolf", "monster", "wolf", (9, 2))]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("text", "bonus"),
    [
        ("I hide behind the reeds", False),
        ("sneak away", False),
        ("duck down", False),
        ("conceal myself", False),
        ("hide as a bonus action", True),
    ],
)
async def test_resolver_matches_hide_text(arena: Arena, text: str, bonus: bool) -> None:
    state, _ = arena(REED_ROWS, KESTREL_IN_REEDS, forced_rolls=HERO_FIRST)
    assert state.pending is not None
    view = party_view(state, "a")
    result = await KeywordTextResolver().resolve(view, state.pending, text)
    assert result == Matched(choice=SimpleChoice(type="hide", bonus=bonus))


@pytest.mark.asyncio
@pytest.mark.parametrize(("text", "bonus"), [("hide", None), ("hide as a bonus action", True)])
async def test_resolver_and_npc_matcher_pick_the_same_option(arena: Arena, text: str, bonus: bool | None) -> None:
    state, _ = arena(REED_ROWS, KESTREL_IN_REEDS, forced_rolls=HERO_FIRST)
    assert state.pending is not None
    resolved = await KeywordTextResolver().resolve(party_view(state, "a"), state.pending, text)
    assert isinstance(resolved, Matched)
    assert resolved.choice == _match(SimpleStep(type="hide", bonus=bonus), state.pending, {})


def test_choice_in_options_checks_simple_cost() -> None:
    pending = PendingChoice(
        actor="hero", kind="turn", options=[SimpleOption(type="hide", label="Hide (bonus action)", cost="bonus_action")]
    )
    assert choice_in_options(pending, SimpleChoice(type="hide", bonus=True))
    assert not choice_in_options(pending, SimpleChoice(type="hide", bonus=False))


def _commanded_state(summoner: Summoner) -> GameState:
    state, _, _, _ = summoner(control="commanded", targetable=False)
    state.creatures["wolf"].position = (3, 1)  # next to the summon: an attack option exists
    state, _ = apply(state, CastChoice(spell=SPELL_ID, slot=1))
    return state


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text", ["have the summon attack the wolf", "command it to bite", "order the {name} to hit wolf"]
)
async def test_keyword_resolver_asks_about_a_summon_command(summoner: Summoner, text: str) -> None:
    state = _commanded_state(summoner)
    assert state.pending is not None
    summon = state.creatures[f"wren.{SPELL_ID}.1"]
    view = party_view(state, "heroes")
    result = await KeywordTextResolver().resolve(view, state.pending, text.format(name=summon.name))
    assert isinstance(result, Ask)
    choices = [answer.choice for answer in result.question.answers]
    assert SummonAttackChoice(summon=summon.id, target="wolf", attack="bite") in choices
    assert all(choice_in_options(state.pending, choice) for choice in choices)
