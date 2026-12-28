from collections.abc import Callable

import pytest

from dnd.content import DamageType
from dnd.engine import apply
from dnd.engine.choices import AttackChoice, AttackOption, SimpleChoice, UseChoice
from dnd.engine.combat import _adjust, take_damage
from dnd.engine.events import ConditionRemoved, DamageDealt, Event, SavingThrowRolled
from dnd.engine.predicates import condition_ids
from dnd.engine.savingthrows import saving_throw
from dnd.engine.state import GameState
from dnd.engine.stats import armor_class

Arena = Callable[..., tuple[GameState, list[Event]]]

ROWS = ["########", "#......#", "########"]
MEMBERS = [("a", "torva", "character", "torva", (1, 1)), ("b", "wolf", "monster", "wolf", (2, 1))]
TORVA_FIRST = [20, 1]
HIT = 15
MISS = 1
GREATAXE_DIE = 6
STRENGTH_MOD = 3
RAGE_DAMAGE = 2
TORVA_MAX_HP = 35
TORVA_AC = 15
RAGE_USES = 3
WOLF_HP = 50
RAW_DAMAGE = 10
SAVE_DC = 12
STRONG_ROLLS = [5, 18]
ROUNDS_OF_RAGE = 10
LOW_HP = 5


@pytest.fixture
def game(arena: Arena) -> GameState:
    state, _ = arena(ROWS, MEMBERS, forced_rolls=TORVA_FIRST)
    assert state.current_actor.id == "torva"
    state.creatures["wolf"].hp = WOLF_HP
    return state


def _rage(state: GameState, action: str = "rage") -> GameState:
    state, _ = apply(state, UseChoice(action=action, target="torva"))
    return state


def _swing(state: GameState, rolls: list[int], *, bonus: bool = False) -> tuple[GameState, list[Event]]:
    state.dice.forced.extend(rolls)
    return apply(state, AttackChoice(attack="greataxe", target="wolf", bonus=bonus))


def _end_turn(state: GameState) -> tuple[GameState, list[Event]]:
    return apply(state, SimpleChoice(type="end_turn"))


def _conditions(state: GameState) -> list[str]:
    return condition_ids(state, state.creatures["torva"])


def _raging_removals(events: list[Event]) -> list[Event]:
    return [event for event in events if isinstance(event, ConditionRemoved) and event.condition == "raging"]


def test_torva_sheet(game: GameState) -> None:
    torva = game.creatures["torva"]
    assert torva.max_hp == TORVA_MAX_HP
    assert armor_class(game, torva)[0] == TORVA_AC
    assert torva.resources["rage"] == RAGE_USES


@pytest.mark.parametrize(("raging", "amount"), [(False, GREATAXE_DIE + STRENGTH_MOD), (True, 11)])
def test_rage_adds_two_to_strength_melee_damage(game: GameState, raging: bool, amount: int) -> None:
    if raging:
        game = _rage(game)
    assert amount == GREATAXE_DIE + STRENGTH_MOD + (RAGE_DAMAGE if raging else 0)
    _, events = _swing(game, [HIT, GREATAXE_DIE])
    (dealt,) = [event for event in events if isinstance(event, DamageDealt)]
    assert dealt.amount == amount


@pytest.mark.parametrize(
    ("damage_type", "taken"), [("slashing", 5), ("piercing", 5), ("bludgeoning", 5), ("fire", RAW_DAMAGE)]
)
def test_rage_halves_physical_damage(game: GameState, damage_type: DamageType, taken: int) -> None:
    torva, wolf = game.creatures["torva"], game.creatures["wolf"]
    assert _adjust(game, torva, wolf, damage_type, RAW_DAMAGE)[0] == RAW_DAMAGE
    game = _rage(game)
    assert _adjust(game, game.creatures["torva"], game.creatures["wolf"], damage_type, RAW_DAMAGE)[0] == taken


@pytest.mark.parametrize(("ability", "mode"), [("str", "advantage"), ("dex", "normal")])
def test_rage_gives_advantage_on_strength_saves_only(game: GameState, ability: str, mode: str) -> None:
    game = _rage(game)
    game.dice.forced.extend(STRONG_ROLLS)
    events: list[Event] = []
    saving_throw(game, game.creatures["torva"], ability, SAVE_DC, events, purpose="effect")  # type: ignore[arg-type]
    (rolled,) = [event for event in events if isinstance(event, SavingThrowRolled)]
    assert rolled.d20.mode == mode


def test_rage_lasts_with_an_attack(game: GameState) -> None:
    game = _rage(game)
    game, _ = _swing(game, [MISS])
    game, _ = _end_turn(game)
    assert "raging" in _conditions(game)


def test_rage_lasts_with_damage_only(game: GameState) -> None:
    game = _rage(game)
    game, _ = _swing(game, [MISS])
    game, _ = _end_turn(game)
    game, _ = _end_turn(game)
    take_damage(game, game.creatures["torva"], 1, False, [], source=game.creatures["wolf"])
    game, events = _end_turn(game)
    assert "raging" in _conditions(game)
    assert _raging_removals(events) == []


def test_rage_lapses_with_neither(game: GameState) -> None:
    game = _rage(game)
    game, _ = _swing(game, [MISS])
    game, _ = _end_turn(game)
    game, _ = _end_turn(game)
    game, events = _end_turn(game)
    assert "raging" not in _conditions(game)
    assert len(_raging_removals(events)) == 1


def test_rage_lapses_on_the_rage_turn_without_an_attack(game: GameState) -> None:
    game = _rage(game)
    game, events = _end_turn(game)
    assert "raging" not in _conditions(game)
    assert len(_raging_removals(events)) == 1


def test_rage_ends_when_dropped_and_no_lapse_trigger_runs(game: GameState) -> None:
    game = _rage(game)
    torva = game.creatures["torva"]
    torva.hp = LOW_HP
    events: list[Event] = []
    take_damage(game, torva, RAW_DAMAGE, False, events, source=game.creatures["wolf"])
    assert torva.hp == 0
    assert not torva.dead
    assert "raging" not in _conditions(game)
    assert len(_raging_removals(events)) == 1
    game, later = _end_turn(game)
    assert _raging_removals(later) == []


def test_rage_ends_after_ten_rounds(game: GameState) -> None:
    game = _rage(game)
    for round_number in range(1, ROUNDS_OF_RAGE + 1):
        assert game.round == round_number
        assert "raging" in _conditions(game)
        game, _ = _swing(game, [MISS])
        game, _ = _end_turn(game)
        game, _ = _end_turn(game)
    assert game.round == ROUNDS_OF_RAGE + 1
    assert "raging" not in _conditions(game)


def test_frenzy_bonus_attack_and_exhaustion(game: GameState) -> None:
    game = _rage(game, "frenzied_rage")
    assert {"raging", "frenzied"} <= set(_conditions(game))
    game, _ = _swing(game, [MISS])
    game, _ = _end_turn(game)
    game, _ = _end_turn(game)
    assert game.pending is not None
    bonus_options = [o for o in game.pending.options if isinstance(o, AttackOption) and o.cost == "bonus_action"]
    assert len(bonus_options) == 1
    game, events = _end_turn(game)
    conditions = _conditions(game)
    assert "raging" not in conditions
    assert "frenzied" not in conditions
    assert "exhaustion" in conditions
    assert len(_raging_removals(events)) == 1
