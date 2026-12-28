from collections.abc import Callable

import pytest

from dnd.engine import apply, party_events
from dnd.engine.choices import AttackChoice, MoveChoice
from dnd.engine.dice import D20Result
from dnd.engine.durations import add_condition
from dnd.engine.events import (
    UNKNOWN,
    AttackRolled,
    Contribution,
    CreatureDowned,
    DamageDealt,
    EncounterEnded,
    Event,
    Healed,
    InitiativeRolled,
    Moved,
    ReactionOffered,
    ResourceSpent,
    SavingThrowRolled,
)
from dnd.engine.state import ActiveCondition, GameState

Arena = Callable[..., tuple[GameState, list[Event]]]

# The hero at (1, 1) sees (1, 3) and (2, 3), but the wall at (2..4, 2) hides (3, 3) and (4, 3).
ROWS = ["#######", "#.....#", "#.###.#", "#.....#", "#######"]
HIDDEN = (4, 3)
HERO = ("a", "hero", "character", "aria", (1, 1))
WOLF_BESIDE_HERO = ("b", "wolf", "monster", "wolf", (2, 1))
HIDDEN_BANDIT = ("b", "bandit", "monster", "bandit", HIDDEN)
HERO_FIRST = [20, 1]
ENEMY_FIRST = [1, 20]
D20 = D20Result(mode="normal", rolls=[12], kept=12)
BONUS = [Contribution(source="dex_mod", kind="add", value=2)]


def _only[T](events: list[Event], kind: type[T]) -> T:
    found = [event for event in events if isinstance(event, kind)]
    assert len(found) == 1
    return found[0]


def _hidden(state: GameState, creature: str) -> GameState:
    moved = state.model_copy(deep=True)
    moved.creatures[creature].position = HIDDEN
    return moved


def test_attack_by_unseen_enemy_is_anonymous(arena: Arena) -> None:
    before, _ = arena(ROWS, [HERO, WOLF_BESIDE_HERO], forced_rolls=[*ENEMY_FIRST, 15, 2, 2])
    after, events = apply(before, AttackChoice(attack="bite", target="hero"))
    # Put the wolf behind the wall in both states: the hero feels the bite but never sees the wolf.
    filtered = party_events(_hidden(before, "wolf"), _hidden(after, "wolf"), "a", events)
    rolled = _only(filtered, AttackRolled)
    assert (rolled.actor, rolled.target, rolled.contributions, rolled.total) == (UNKNOWN, "hero", [], None)
    assert rolled.target_ac == _only(events, AttackRolled).target_ac
    dealt = _only(filtered, DamageDealt)
    assert (dealt.target, dealt.source, dealt.dice, dealt.contributions, dealt.raw_amount) == (
        "hero",
        UNKNOWN,
        [],
        [],
        None,
    )
    assert dealt.amount == _only(events, DamageDealt).amount


def test_attack_on_enemy_hides_its_ac(arena: Arena) -> None:
    bandit = ("b", "bandit", "monster", "bandit", (2, 1))
    before, _ = arena(ROWS, [HERO, bandit], forced_rolls=[*HERO_FIRST, 15, 2])
    after, events = apply(before, AttackChoice(attack="longsword", target="bandit"))
    original = _only(events, AttackRolled)
    rolled = _only(party_events(before, after, "a", events), AttackRolled)
    assert (rolled.actor, rolled.target, rolled.target_ac) == ("hero", "bandit", None)
    assert (rolled.contributions, rolled.total) == (original.contributions, original.total)
    assert original.target_ac is not None


@pytest.mark.parametrize(("to", "seen_path"), [((1, 3), [(2, 3), (1, 3)]), ((3, 3), None)])
def test_foreign_move_keeps_only_seen_cells(
    arena: Arena, to: tuple[int, int], seen_path: list[tuple[int, int]] | None
) -> None:
    before, _ = arena(ROWS, [HERO, HIDDEN_BANDIT], forced_rolls=ENEMY_FIRST)
    after, events = apply(before, MoveChoice(to=to))
    filtered = [event for event in party_events(before, after, "a", events) if isinstance(event, Moved)]
    assert [event.path for event in filtered] == ([] if seen_path is None else [seen_path])
    assert _only(party_events(before, after, "b", events), Moved) == _only(events, Moved)


@pytest.mark.parametrize(
    ("event", "party", "kept"),
    [
        (ResourceSpent(actor="hero", resource="second_wind", remaining=0), "a", True),
        (ResourceSpent(actor="hero", resource="second_wind", remaining=0), "b", False),
        (ReactionOffered(actor="wolf", trigger="opportunity_attack", against="hero"), "b", True),
        (ReactionOffered(actor="wolf", trigger="opportunity_attack", against="hero"), "a", False),
    ],
)
def test_own_resource_and_reaction_events_only(arena: Arena, event: Event, party: str, *, kept: bool) -> None:
    state, _ = arena(ROWS, [HERO, WOLF_BESIDE_HERO])
    assert party_events(state, state, party, [event]) == ([event] if kept else [])


def test_initiative_lists_known_creatures_only(arena: Arena) -> None:
    state, events = arena(ROWS, [HERO, WOLF_BESIDE_HERO, HIDDEN_BANDIT])
    order = _only(party_events(state, state, "a", events), InitiativeRolled).order
    assert sorted(entry.actor for entry in order) == ["hero", "wolf"]
    assert len(_only(events, InitiativeRolled).order) == 3


@pytest.mark.parametrize(
    ("event", "redacted"),
    [
        (
            SavingThrowRolled(
                actor="wolf",
                ability="dex",
                dc=13,
                d20=D20,
                contributions=BONUS,
                total=14,
                success=True,
                purpose="effect",
            ),
            {"contributions": [], "total": None},
        ),
        (
            DamageDealt(
                target="wolf",
                source="hero",
                amount=3,
                raw_amount=6,
                damage_type="fire",
                dice=[6],
                contributions=[],
                adjustment="resisted",
            ),
            {},
        ),
        (
            DamageDealt(
                target="hero",
                source="burning",
                amount=3,
                raw_amount=3,
                damage_type="fire",
                dice=[3],
                contributions=[],
                adjustment="none",
            ),
            {},
        ),
        (Healed(target="wolf", source="potion", amount=4, rolled=7, dice=[5]), {"dice": [], "rolled": None}),
        (Healed(target="hero", source="wolf", amount=4, rolled=7, dice=[5]), {}),
    ],
)
def test_foreign_numbers_are_redacted(arena: Arena, event: Event, redacted: dict[str, object]) -> None:
    state, _ = arena(ROWS, [HERO, WOLF_BESIDE_HERO])
    assert party_events(state, state, "a", [event]) == [event.model_copy(update=redacted)]


@pytest.mark.parametrize(
    ("event", "kept"),
    [
        (Healed(target="bandit", source="potion", amount=4, rolled=7, dice=[5]), False),
        (
            SavingThrowRolled(
                actor="bandit",
                ability="dex",
                dc=13,
                d20=D20,
                contributions=[],
                total=12,
                success=True,
                purpose="effect",
            ),
            False,
        ),
        (CreatureDowned(target="bandit", dead=False), False),
        (CreatureDowned(target="hero", dead=False), True),
        (
            DamageDealt(
                target="bandit",
                source="hero",
                amount=3,
                raw_amount=3,
                damage_type="fire",
                dice=[3],
                contributions=[],
                adjustment="none",
            ),
            False,
        ),
        (
            AttackRolled(
                actor="bandit",
                target="bandit",
                attack="scimitar",
                d20=D20,
                contributions=[],
                total=12,
                target_ac=12,
                hit=True,
                crit=False,
            ),
            False,
        ),
        (EncounterEnded(winner="b", round=2), True),
    ],
)
def test_events_are_kept_only_when_known(arena: Arena, event: Event, *, kept: bool) -> None:
    state, _ = arena(ROWS, [HERO, HIDDEN_BANDIT])
    assert party_events(state, state, "a", [event]) == ([event] if kept else [])


def test_debug_keeps_everything(arena: Arena) -> None:
    before, _ = arena(ROWS, [HERO, HIDDEN_BANDIT], forced_rolls=ENEMY_FIRST)
    after, events = apply(before, MoveChoice(to=(3, 3)))
    assert party_events(before, after, "a", events, debug=True) == events


def test_found_mover_shows_only_its_final_cell(arena: Arena) -> None:
    before, _ = arena(ROWS, [HERO, HIDDEN_BANDIT], forced_rolls=ENEMY_FIRST)
    bandit = before.creatures["bandit"]
    add_condition(before, bandit, ActiveCondition(condition="hidden", source="bandit", stealth_dc=0), [])
    after, events = apply(before, MoveChoice(to=(1, 3)))
    assert not any(active.condition == "hidden" for active in after.creatures["bandit"].conditions)  # found on arrival
    moved = _only(party_events(before, after, "a", events), Moved)
    assert moved.path == [(1, 3)]
