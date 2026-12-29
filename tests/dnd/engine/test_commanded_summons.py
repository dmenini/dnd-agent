import pytest

from dnd.engine.apply import apply
from dnd.engine.choices import (
    CastChoice,
    IllegalChoice,
    SimpleChoice,
    SummonAttackChoice,
    SummonAttackOption,
    SummonMoveChoice,
    SummonMoveOption,
)
from dnd.engine.events import AttackRolled, Moved, ReactionOffered
from dnd.engine.state import GameState
from dnd.engine.summons import vanish
from tests.dnd.conftest import SPELL_ID, WREN_SPELL_ATTACK, Summoner

SUMMON = f"wren.{SPELL_ID}.1"
SUMMON_START = (2, 1)
NEXT_TO_WOLF = [(3, 2), (4, 2)]
SUMMON_TO_HIT = WREN_SPELL_ATTACK + 2
D20 = 10
SLOW_SPEED_FT = 20
WOLF_SPEED_FT = 40


def _commanded(summoner: Summoner, **fields: object) -> GameState:
    """Wren has cast the spell with her action; the commanded summon stands next to her and cannot be targeted."""
    summon_fields: dict[str, object] = {"targetable": False, **fields}
    state, _, _, _ = summoner(control="commanded", **summon_fields)
    state, _ = apply(state, CastChoice(spell=SPELL_ID, slot=1))
    assert state.creatures[SUMMON].position == SUMMON_START
    return state


def _summon_options(state: GameState) -> list[SummonMoveOption | SummonAttackOption]:
    assert state.pending is not None
    return [option for option in state.pending.options if isinstance(option, SummonMoveOption | SummonAttackOption)]


def _next_wren_turn(state: GameState) -> GameState:
    state, _ = apply(state, SimpleChoice(type="end_turn"))
    assert state.pending is not None
    assert state.pending.actor == "wolf"
    state, _ = apply(state, SimpleChoice(type="end_turn"))
    assert state.pending is not None
    assert state.pending.actor == "wren"
    return state


def test_commanding_costs_the_bonus_action_once_per_turn(summoner: Summoner) -> None:
    state = _commanded(summoner)
    assert [(option.type, option.cost) for option in _summon_options(state)] == [("summon_move", "bonus_action")]
    state, events = apply(state, SummonMoveChoice(summon=SUMMON, to=NEXT_TO_WOLF[-1], via=NEXT_TO_WOLF[:-1]))
    wren = state.creatures["wren"]
    assert (wren.budget.bonus_actions, wren.budget.summon_commanded) == (0, True)
    assert [(event.actor, event.path) for event in events if isinstance(event, Moved)] == [(SUMMON, NEXT_TO_WOLF)]
    assert state.pending is not None
    assert state.pending.actor == "wren"
    options = _summon_options(state)
    assert [(option.type, option.cost) for option in options] == [("summon_move", "free"), ("summon_attack", "free")]
    state, _ = apply(state, SummonAttackChoice(summon=SUMMON, target="wolf", attack="bite"))
    state, _ = apply(state, SummonMoveChoice(summon=SUMMON, to=(4, 1)))
    assert state.creatures[SUMMON].position == (4, 1)
    assert state.creatures["wren"].budget.bonus_actions == 0


def test_first_command_needs_the_bonus_action(summoner: Summoner) -> None:
    state, wren, _, _ = summoner(control="commanded", targetable=False)
    wren.budget.bonus_actions = 0
    state, _ = apply(state, CastChoice(spell=SPELL_ID, slot=1))
    assert _summon_options(state) == []
    with pytest.raises(IllegalChoice):
        apply(state, SummonMoveChoice(summon=SUMMON, to=NEXT_TO_WOLF[-1], via=NEXT_TO_WOLF[:-1]))


def test_summon_spends_its_own_movement(summoner: Summoner) -> None:
    state = _commanded(summoner)
    state.creatures[SUMMON].speed_ft = SLOW_SPEED_FT
    state = _next_wren_turn(state)
    wren_movement = state.creatures["wren"].budget.movement_left_ft
    path = [(2, 2), (3, 2), (3, 3), (4, 3)]
    state, _ = apply(state, SummonMoveChoice(summon=SUMMON, to=path[-1], via=path[:-1]))
    assert state.creatures[SUMMON].position == (4, 3)
    assert state.creatures[SUMMON].budget.movement_left_ft == 0
    assert state.creatures["wren"].budget.movement_left_ft == wren_movement
    assert [option.type for option in _summon_options(state)] == ["summon_attack"]
    with pytest.raises(IllegalChoice):
        apply(state, SummonMoveChoice(summon=SUMMON, to=(4, 2)))


def test_attack_uses_summon_stats(summoner: Summoner) -> None:
    state = _commanded(summoner, attack_bonus="spell_attack + 2")
    state, _ = apply(state, SummonMoveChoice(summon=SUMMON, to=NEXT_TO_WOLF[-1], via=NEXT_TO_WOLF[:-1]))
    state.dice.forced = [D20]
    state, events = apply(state, SummonAttackChoice(summon=SUMMON, target="wolf", attack="bite"))
    rolls = [event for event in events if isinstance(event, AttackRolled)]
    assert [(roll.actor, roll.target, roll.total) for roll in rolls] == [(SUMMON, "wolf", D20 + SUMMON_TO_HIT)]
    assert state.creatures[SUMMON].budget.actions == 0
    assert state.creatures["wren"].budget.actions == 0
    assert [option.type for option in _summon_options(state)] == ["summon_move"]


def test_budget_resets_on_owner_turn_start(summoner: Summoner) -> None:
    state = _commanded(summoner)
    state, _ = apply(state, SummonMoveChoice(summon=SUMMON, to=NEXT_TO_WOLF[-1], via=NEXT_TO_WOLF[:-1]))
    state, _ = apply(state, SummonAttackChoice(summon=SUMMON, target="wolf", attack="bite"))
    state = _next_wren_turn(state)
    summon = state.creatures[SUMMON]
    assert (summon.budget.movement_left_ft, summon.budget.actions) == (WOLF_SPEED_FT, 1)
    wren = state.creatures["wren"]
    assert (wren.budget.bonus_actions, wren.budget.summon_commanded) == (1, False)
    costs = [(option.type, option.cost) for option in _summon_options(state)]
    assert costs == [("summon_move", "bonus_action"), ("summon_attack", "bonus_action")]


def test_no_options_for_gone_summon(summoner: Summoner) -> None:
    state = _commanded(summoner)
    state = _next_wren_turn(state)
    vanish(state, state.creatures[SUMMON], "expired", [])
    state = _next_wren_turn(state)
    assert _summon_options(state) == []
    with pytest.raises(IllegalChoice):
        apply(state, SummonMoveChoice(summon=SUMMON, to=(2, 2)))


def test_illegal_choice_for_summon_of_other_owner(summoner: Summoner) -> None:
    state = _commanded(summoner)
    state, _ = apply(state, SummonMoveChoice(summon=SUMMON, to=NEXT_TO_WOLF[-1], via=NEXT_TO_WOLF[:-1]))
    state, _ = apply(state, SimpleChoice(type="end_turn"))
    assert state.pending is not None
    assert state.pending.actor == "wolf"
    assert _summon_options(state) == []
    with pytest.raises(IllegalChoice):
        apply(state, SummonMoveChoice(summon=SUMMON, to=(4, 1)))
    with pytest.raises(IllegalChoice):
        apply(state, SummonAttackChoice(summon=SUMMON, target="wolf", attack="bite"))


def test_commanded_summon_attack_respects_range_and_reach(summoner: Summoner) -> None:
    state = _commanded(summoner)
    with pytest.raises(IllegalChoice):
        apply(state, SummonAttackChoice(summon=SUMMON, target="wolf", attack="bite"))
    state, _ = apply(state, SummonMoveChoice(summon=SUMMON, to=(3, 2)))
    assert [option.type for option in _summon_options(state)] == ["summon_move"]
    state, _ = apply(state, SummonMoveChoice(summon=SUMMON, to=(4, 2)))
    attacks = [option for option in _summon_options(state) if isinstance(option, SummonAttackOption)]
    assert [(option.summon, option.attack, option.targets) for option in attacks] == [(SUMMON, "bite", ["wolf"])]


def test_targetable_summon_provokes_opportunity_attacks(summoner: Summoner) -> None:
    state = _commanded(summoner, targetable=True)
    state, _ = apply(state, SummonMoveChoice(summon=SUMMON, to=NEXT_TO_WOLF[-1], via=NEXT_TO_WOLF[:-1]))
    state, events = apply(state, SummonMoveChoice(summon=SUMMON, to=(2, 1), via=[(3, 1)]))
    offers = [event for event in events if isinstance(event, ReactionOffered)]
    assert [(offer.actor, offer.against) for offer in offers] == [("wolf", SUMMON)]
    state, _ = apply(state, SimpleChoice(type="decline"))
    assert state.creatures[SUMMON].position == (2, 1)
    assert state.pending is not None
    assert (state.pending.actor, state.pending.kind) == ("wren", "turn")


def test_summon_move_option_has_the_move_shape(summoner: Summoner) -> None:
    state = _commanded(summoner)
    move = next(option for option in _summon_options(state) if isinstance(option, SummonMoveOption))
    assert move.reachable["3,1"] == 5  # feet, keyed "x,y" as `MoveOption.reachable`
    state, _ = apply(state, SummonMoveChoice(summon=SUMMON, to=(4, 2), via=[(3, 1)]))
    assert state.creatures[SUMMON].position == (4, 2)
