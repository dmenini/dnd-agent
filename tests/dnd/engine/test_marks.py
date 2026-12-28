from collections.abc import Callable

import pytest
from pydantic import TypeAdapter

from dnd.content import ContentDB, Mark, Predicate
from dnd.engine import apply
from dnd.engine.choices import SimpleChoice
from dnd.engine.combat import resolve_attack, take_damage
from dnd.engine.events import Event
from dnd.engine.predicates import evaluate_predicate
from dnd.engine.profiles import attack_profiles
from dnd.engine.savingthrows import saving_throw
from dnd.engine.state import GameState

Arena = Callable[..., tuple[GameState, list[Event]]]

ROWS = ["########", "#......#", "########"]
MEMBERS = [
    ("a", "aria", "character", "aria", (1, 1)),
    ("a", "bram", "character", "aria", (2, 1)),
    ("b", "wolf", "monster", "wolf", (6, 1)),
]
ARIA_FIRST = [20, 10, 1]
HIT_ROLL = 15


def _predicate(**fields: object) -> Predicate:
    return TypeAdapter(Predicate).validate_python(fields)


def _game(arena: Arena) -> GameState:
    state, _ = arena(ROWS, MEMBERS, forced_rolls=ARIA_FIRST)
    assert state.current_actor.id == "aria"
    return state


@pytest.mark.parametrize("mark", ["attacked_hostile", "took_damage"])
def test_marks_set_and_cleared(arena: Arena, mark: Mark) -> None:
    state = _game(arena)
    aria, wolf = state.creatures["aria"], state.creatures["wolf"]
    if mark == "attacked_hostile":
        resolve_attack(state, aria, wolf, attack_profiles(aria)[0], [])
    else:
        state, _ = apply(state, SimpleChoice(type="end_turn"))
        state, _ = apply(state, SimpleChoice(type="end_turn"))  # bram's turn
        assert state.current_actor.id == "wolf"  # the damage comes on the enemy turn
        aria = state.creatures["aria"]
        take_damage(state, aria, 1, False, [], source=state.creatures["wolf"])
        state, _ = apply(state, SimpleChoice(type="end_turn"))
        assert state.current_actor.id == "aria"
    assert state.creatures["aria"].marks == [mark]
    take_damage(state, state.creatures["wolf"], 1, False, [])
    state, _ = apply(state, SimpleChoice(type="end_turn"))
    assert state.creatures["aria"].marks == []
    assert state.creatures["wolf"].marks == ["took_damage"]  # a turn end clears only its own creature's marks


def test_marks_have_no_duplicates(arena: Arena) -> None:
    state = _game(arena)
    aria = state.creatures["aria"]
    take_damage(state, aria, 1, False, [])
    take_damage(state, aria, 1, False, [])
    assert aria.marks == ["took_damage"]


def test_attacking_an_ally_sets_no_hostile_mark(arena: Arena) -> None:
    state = _game(arena)
    aria = state.creatures["aria"]
    resolve_attack(state, aria, state.creatures["bram"], attack_profiles(aria)[0], [])
    assert aria.marks == []


def test_forced_save_sets_no_attack_mark(arena: Arena) -> None:
    state = _game(arena)
    aria = state.creatures["aria"]
    saving_throw(state, state.creatures["wolf"], "dex", 10, [], purpose="spell", source=aria)
    assert aria.marks == []


@pytest.mark.parametrize(("dagger", "expected"), [(False, True), (True, False)])
def test_attack_uses_ability_reads_the_profile(arena: Arena, content: ContentDB, dagger: bool, expected: bool) -> None:
    state = _game(arena)
    aria = state.creatures["aria"]
    if dagger:
        aria.weapons = [content.weapons["dagger"]]
        aria.abilities["dex"] = aria.abilities["str"] + 2
    profile = attack_profiles(aria)[0]
    predicate = _predicate(type="attack_uses_ability", ability="str")
    assert evaluate_predicate(state, predicate, aria, None, profile) is expected


@pytest.mark.parametrize(("actor_id", "expected"), [("aria", True), ("wolf", False)])
def test_actor_turn(arena: Arena, actor_id: str, expected: bool) -> None:
    state = _game(arena)
    actor = state.creatures[actor_id]
    assert evaluate_predicate(state, _predicate(type="actor_turn"), actor, None, None) is expected


@pytest.mark.parametrize(("has_source", "expected"), [(True, True), (False, False)])
def test_source_visible(arena: Arena, has_source: bool, expected: bool) -> None:
    state = _game(arena)
    source = state.creatures["wolf"] if has_source else None
    result = evaluate_predicate(
        state, _predicate(type="source_visible"), state.creatures["aria"], None, None, source=source
    )
    assert result is expected


def test_marked_reads_the_actor(arena: Arena) -> None:
    state = _game(arena)
    aria = state.creatures["aria"]
    predicate = _predicate(type="marked", mark="took_damage")
    assert not evaluate_predicate(state, predicate, aria, None, None)
    aria.add_mark("took_damage")
    assert evaluate_predicate(state, predicate, aria, None, None)


def test_a_skipped_turn_still_clears_marks(arena: Arena) -> None:
    members = [*MEMBERS, ("b", "wolf_2", "monster", "wolf", (5, 1))]
    state, _ = arena(ROWS, members, forced_rolls=[20, 10, 5, 1])
    assert state.turn_order == ["aria", "bram", "wolf", "wolf_2"]
    sleeper = state.creatures["wolf"]
    sleeper.hp = 0
    sleeper.death_saves.stable = True
    sleeper.add_mark("took_damage")
    state, _ = apply(state, SimpleChoice(type="end_turn"))
    state, _ = apply(state, SimpleChoice(type="end_turn"))
    assert state.current_actor.id == "wolf_2"
    assert state.creatures["wolf"].marks == []


def test_source_visible_needs_the_savers_own_line_of_sight(arena: Arena) -> None:
    rows = ["#########", "#.......#", "#.#######", "#.......#", "#########"]
    members = [
        ("a", "aria", "character", "aria", (1, 3)),
        ("a", "bram", "character", "aria", (6, 1)),
        ("b", "wolf", "monster", "wolf", (7, 1)),
    ]
    state, _ = arena(rows, members, forced_rolls=ARIA_FIRST)
    wolf, aria, bram = state.creatures["wolf"], state.creatures["aria"], state.creatures["bram"]
    predicate = _predicate(type="source_visible")
    assert evaluate_predicate(state, predicate, bram, None, None, source=wolf)
    assert not evaluate_predicate(state, predicate, aria, None, None, source=wolf)
