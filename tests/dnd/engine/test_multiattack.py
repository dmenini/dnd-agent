from collections.abc import Callable

import pytest

from dnd.content import ContentDB
from dnd.engine import apply
from dnd.engine.choices import AttackChoice, AttackOption, SimpleChoice
from dnd.engine.events import Event
from dnd.engine.state import GameState

Arena = Callable[..., tuple[GameState, list[Event]]]

ROWS = ["########", "#......#", "#......#", "#......#", "########"]
BRUTE_NEXT_TO_HERO = [("a", "hero", "character", "aria", (2, 2)), ("b", "brute", "monster", "brute", (3, 2))]
BRUTE_FIRST = [1, 20]
SWINGS = 2


def _brute(content: ContentDB) -> dict:
    return {"brute": content.monsters["wolf"].model_copy(update={"id": "brute", "attacks_per_action": SWINGS})}


def _can_attack(state: GameState) -> bool:
    return any(isinstance(option, AttackOption) for option in state.pending.options)  # type: ignore[union-attr]


def test_second_swing_costs_no_action(arena: Arena, content: ContentDB) -> None:
    state, _ = arena(ROWS, BRUTE_NEXT_TO_HERO, forced_rolls=BRUTE_FIRST, monsters=_brute(content))
    state, _ = apply(state, AttackChoice(attack="bite", target="hero"))
    brute = state.creatures["brute"]
    assert (brute.budget.actions, brute.budget.attacks_left) == (0, 1)
    assert _can_attack(state)
    state, _ = apply(state, AttackChoice(attack="bite", target="hero"))
    assert (state.creatures["brute"].budget.actions, state.creatures["brute"].budget.attacks_left) == (0, 0)
    assert not _can_attack(state)
    assert state.creatures["brute"].budget.attacks_made == SWINGS


def test_unused_swings_do_not_carry_to_the_next_turn(arena: Arena, content: ContentDB) -> None:
    state, _ = arena(ROWS, BRUTE_NEXT_TO_HERO, forced_rolls=BRUTE_FIRST, monsters=_brute(content))
    state, _ = apply(state, AttackChoice(attack="bite", target="hero"))
    state, _ = apply(state, SimpleChoice(type="end_turn"))
    state, _ = apply(state, SimpleChoice(type="end_turn"))
    assert state.pending.actor == "brute"  # type: ignore[union-attr]
    assert state.creatures["brute"].budget.attacks_left == 0
    assert state.creatures["brute"].budget.actions == 1


@pytest.mark.parametrize("ref", ["wolf", "ghoul"])
def test_single_attack_monsters_stay_single(arena: Arena, ref: str) -> None:
    members = [("a", "hero", "character", "aria", (2, 2)), ("b", "foe", "monster", ref, (3, 2))]
    state, _ = arena(ROWS, members, forced_rolls=BRUTE_FIRST)
    attack = next(a.id for a in state.creatures["foe"].attacks)
    state, _ = apply(state, AttackChoice(attack=attack, target="hero"))
    assert state.creatures["foe"].budget.attacks_left == 0
    assert not _can_attack(state)
