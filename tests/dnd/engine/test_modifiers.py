from collections.abc import Callable

import pytest
from pytest_mock import MockerFixture

from dnd.content import Cell, Rule
from dnd.engine.dice import Dice
from dnd.engine.events import Event
from dnd.engine.modifiers import Query, query
from dnd.engine.options import turn_options
from dnd.engine.profiles import attack_profiles
from dnd.engine.state import ActiveCondition, GameState, SourcedRule

Arena = Callable[..., tuple[GameState, list[Event]]]

ROWS = ["........", "........", "........"]


def _condition(condition: str) -> ActiveCondition:
    return ActiveCondition(condition=condition, source="test")


def _duel(arena: Arena, attacker_at: Cell = (2, 1)) -> GameState:
    state, _ = arena(
        ROWS,
        [("heroes", "aria", "character", "aria", (1, 1)), ("bad", "wolf_1", "monster", "wolf", attacker_at)],
    )
    return state


def test_archery_adds_two_to_ranged_attack_only(arena: Arena) -> None:
    state, _ = arena(
        ROWS,
        [("heroes", "bram", "character", "bram", (0, 0)), ("bad", "wolf_1", "monster", "wolf", (3, 0))],
    )
    longbow, shortsword = attack_profiles(state.creatures["bram"])
    ranged = query(state, Query(kind="attack_roll", actor="bram", target="wolf_1", attack=longbow))
    melee = query(state, Query(kind="attack_roll", actor="bram", target="wolf_1", attack=shortsword))
    assert (ranged.add, melee.add) == (2, 0)
    assert [(item.source, item.value) for item in ranged.contributions] == [("archery", 2)]


@pytest.mark.parametrize(("second_wolf_at", "mode"), [((2, 2), "advantage"), ((6, 2), "normal")])
def test_pack_tactics_needs_adjacent_ally(arena: Arena, second_wolf_at: Cell, mode: str) -> None:
    state, _ = arena(
        ROWS,
        [
            ("heroes", "aria", "character", "aria", (1, 1)),
            ("bad", "wolf_1", "monster", "wolf", (0, 0)),
            ("bad", "wolf_2", "monster", "wolf", second_wolf_at),
        ],
    )
    (bite,) = attack_profiles(state.creatures["wolf_1"])
    result = query(state, Query(kind="attack_roll", actor="wolf_1", target="aria", attack=bite))
    assert result.mode == mode


def test_pack_tactics_ignores_incapacitated_ally(arena: Arena) -> None:
    state, _ = arena(
        ROWS,
        [
            ("heroes", "aria", "character", "aria", (1, 1)),
            ("bad", "wolf_1", "monster", "wolf", (0, 0)),
            ("bad", "wolf_2", "monster", "wolf", (2, 2)),
        ],
    )
    state.creatures["wolf_2"].conditions.append(_condition("unconscious"))
    (bite,) = attack_profiles(state.creatures["wolf_1"])
    result = query(state, Query(kind="attack_roll", actor="wolf_1", target="aria", attack=bite))
    assert result.mode == "normal"


@pytest.mark.parametrize(("attacker_at", "mode"), [((2, 1), "advantage"), ((5, 1), "disadvantage")])
def test_prone_target_by_distance(arena: Arena, attacker_at: Cell, mode: str) -> None:
    state = _duel(arena, attacker_at)
    state.creatures["aria"].conditions.append(_condition("prone"))
    (bite,) = attack_profiles(state.creatures["wolf_1"])
    result = query(state, Query(kind="attack_roll", actor="wolf_1", target="aria", attack=bite))
    assert result.mode == mode


def test_advantage_and_disadvantage_cancel(arena: Arena) -> None:
    state = _duel(arena)
    state.creatures["aria"].conditions.append(_condition("prone"))
    state.creatures["wolf_1"].conditions.append(_condition("prone"))
    (bite,) = attack_profiles(state.creatures["wolf_1"])
    result = query(state, Query(kind="attack_roll", actor="wolf_1", target="aria", attack=bite))
    kinds = {item.kind for item in result.contributions}
    assert {"advantage", "disadvantage"} <= kinds
    assert result.mode == "normal"


def test_unconscious_applies_prone_rules_once(arena: Arena) -> None:
    state = _duel(arena)
    aria = state.creatures["aria"]
    aria.conditions.extend([_condition("unconscious"), _condition("prone")])
    (bite,) = attack_profiles(state.creatures["wolf_1"])
    result = query(state, Query(kind="attack_roll", actor="wolf_1", target="aria", attack=bite))
    assert result.mode == "advantage"
    assert result.auto_crit
    assert [item.source for item in result.contributions].count("prone") == 1


def test_unconscious_auto_fails_dex_save(arena: Arena) -> None:
    state = _duel(arena)
    state.creatures["aria"].conditions.append(_condition("unconscious"))
    dex = query(state, Query(kind="saving_throw", actor="aria", ability="dex"))
    wis = query(state, Query(kind="saving_throw", actor="aria", ability="wis"))
    assert (dex.auto_fail, wis.auto_fail) == (True, False)


def test_dodging_gives_dex_save_advantage_only(arena: Arena) -> None:
    state = _duel(arena)
    state.creatures["aria"].conditions.append(_condition("dodging"))
    dex = query(state, Query(kind="saving_throw", actor="aria", ability="dex"))
    strength = query(state, Query(kind="saving_throw", actor="aria", ability="str"))
    assert (dex.mode, strength.mode) == ("advantage", "normal")


def test_add_dice_are_rolled_and_recorded(arena: Arena) -> None:
    state = _duel(arena)
    state.creatures["aria"].rules.append(SourcedRule(source="bless", rule=Rule(affects="attack_roll", add="1d4")))
    state.dice.forced.append(3)
    (profile, *_) = attack_profiles(state.creatures["aria"])
    result = query(state, Query(kind="attack_roll", actor="aria", target="wolf_1", attack=profile))
    assert result.add == 3
    assert result.contributions[0].dice == [3]


def test_listing_options_rolls_no_dice(arena: Arena, mocker: MockerFixture) -> None:
    state, _ = arena(
        ROWS,
        [
            ("heroes", "aria", "character", "aria", (1, 1)),
            ("bad", "wolf_1", "monster", "wolf", (2, 1)),
            ("bad", "wolf_2", "monster", "wolf", (1, 2)),
        ],
    )
    state.creatures["aria"].conditions.append(_condition("blessed"))
    die = mocker.spy(Dice, "die")
    turn_options(state, state.creatures["aria"])
    assert die.call_count == 0


def test_modes_only_query_skips_added_dice(arena: Arena) -> None:
    state = _duel(arena)
    state.creatures["aria"].conditions.append(_condition("blessed"))
    (profile, *_) = attack_profiles(state.creatures["aria"])
    request = Query(kind="attack_roll", actor="aria", target="wolf_1", attack=profile, modes_only=True)
    counter_before = state.dice.counter
    result = query(state, request)
    assert (result.add, result.contributions, state.dice.counter) == (0, [], counter_before)
