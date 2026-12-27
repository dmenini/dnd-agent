from collections.abc import Callable

import pytest

from dnd.engine import apply, preview_move
from dnd.engine.choices import (
    SIMPLE_COSTS,
    AttackChoice,
    AttackOption,
    Choice,
    IllegalChoice,
    MoveChoice,
    MoveOption,
    OpportunityAttackOption,
    PendingChoice,
    SimpleChoice,
    SimpleOption,
    UseOption,
)
from dnd.engine.events import ConditionAdded, ConditionRemoved, Event, Moved, TurnEnded, TurnStarted
from dnd.engine.options import turn_options
from dnd.engine.state import ActiveCondition, GameState

Arena = Callable[..., tuple[GameState, list[Event]]]

ROWS = ["########", "#......#", "#......#", "#......#", "########"]
DUEL = [("a", "hero", "character", "aria", (1, 1)), ("b", "wolf", "monster", "wolf", (6, 3))]
CORRIDOR = ["#######", "#.....#", "#######"]
ALLY_CORRIDOR = [
    ("a", "hero", "character", "aria", (1, 1)),
    ("a", "friend", "character", "bram", (2, 1)),
    ("b", "wolf", "monster", "wolf", (5, 1)),
]
HERO_FIRST = [20, 1, 1]


def _option_types(state: GameState) -> list[str]:
    assert state.pending is not None
    return [option.type for option in state.pending.options]


def _refresh_pending(state: GameState) -> None:
    state.pending = PendingChoice(actor="hero", kind="turn", options=turn_options(state, state.creatures["hero"]))


def test_apply_does_not_mutate_input(arena: Arena) -> None:
    state, _ = arena(ROWS, DUEL, forced_rolls=[20, 1])
    before = state.model_dump()
    new_state, _ = apply(state, SimpleChoice(type="dash"))
    assert state.model_dump() == before
    assert new_state.history == [SimpleChoice(type="dash")]


@pytest.mark.parametrize(
    "choice",
    [
        SimpleChoice(type="decline"),
        MoveChoice(to=(0, 0)),
        MoveChoice(to=(6, 3)),
        AttackChoice(attack="longsword", target="wolf"),
    ],
)
def test_illegal_choices_raise(arena: Arena, choice: Choice) -> None:
    state, _ = arena(ROWS, DUEL, forced_rolls=[20, 1])
    before = state.model_dump()
    with pytest.raises(IllegalChoice):
        apply(state, choice)
    assert state.model_dump() == before


def test_turn_start_options_and_budget(arena: Arena) -> None:
    state, events = arena(ROWS, DUEL, forced_rolls=[20, 1])
    assert _option_types(state) == ["move", "dash", "disengage", "dodge", "use", "use", "end_turn"]
    assert state.creatures["hero"].budget.movement_left_ft == 30
    assert any(isinstance(event, TurnStarted) and event.actor == "hero" for event in events)
    move = state.pending.options[0]  # type: ignore[union-attr]
    assert isinstance(move, MoveOption)
    assert move.reachable["2,1"] == 5
    assert "6,3" not in move.reachable


def test_end_turn_advances_and_wraps_round(arena: Arena) -> None:
    state, _ = arena(ROWS, DUEL, forced_rolls=[20, 1])
    state, events = apply(state, SimpleChoice(type="end_turn"))
    assert state.current_actor.id == "wolf"
    assert state.round == 1
    assert [type(event) for event in events if isinstance(event, TurnEnded | TurnStarted)] == [TurnEnded, TurnStarted]
    state, _ = apply(state, SimpleChoice(type="end_turn"))
    assert (state.current_actor.id, state.round) == ("hero", 2)


def test_dash_doubles_movement_and_spends_action(arena: Arena) -> None:
    state, _ = arena(ROWS, DUEL, forced_rolls=[20, 1])
    state, _ = apply(state, SimpleChoice(type="dash"))
    assert state.creatures["hero"].budget.movement_left_ft == 60
    assert state.creatures["hero"].budget.actions == 0
    assert not {"dash", "dodge", "disengage"} & set(_option_types(state))


def test_disengage_sets_flag(arena: Arena) -> None:
    state, _ = arena(ROWS, DUEL, forced_rolls=[20, 1])
    state, _ = apply(state, SimpleChoice(type="disengage"))
    assert state.creatures["hero"].budget.disengaged
    assert state.creatures["hero"].budget.actions == 0


def test_dodge_expires_at_start_of_own_turn(arena: Arena) -> None:
    state, _ = arena(ROWS, DUEL, forced_rolls=[20, 1])
    state, events = apply(state, SimpleChoice(type="dodge"))
    assert [c.condition for c in state.creatures["hero"].conditions] == ["dodging"]
    assert ConditionAdded(target="hero", condition="dodging") in events
    state, _ = apply(state, SimpleChoice(type="end_turn"))
    assert [c.condition for c in state.creatures["hero"].conditions] == ["dodging"]
    state, events = apply(state, SimpleChoice(type="end_turn"))
    assert state.creatures["hero"].conditions == []
    assert ConditionRemoved(target="hero", condition="dodging") in events
    assert state.creatures["hero"].budget.actions == 1


def test_move_spends_feet_and_updates_position(arena: Arena) -> None:
    state, _ = arena(ROWS, DUEL, forced_rolls=[20, 1])
    state, events = apply(state, MoveChoice(to=(4, 3)))
    hero = state.creatures["hero"]
    assert hero.position == (4, 3)
    assert hero.budget.movement_left_ft == 15
    moved = [event for event in events if isinstance(event, Moved)]
    assert [(m.path[-1], m.feet) for m in moved] == [((4, 3), 15)]
    assert state.pending is not None
    assert state.pending.actor == "hero"


def test_prone_movement_and_stand_up(arena: Arena) -> None:
    state, _ = arena(ROWS, DUEL, forced_rolls=[20, 1])
    state.creatures["hero"].conditions.append(ActiveCondition(condition="prone", source="test", expires="never"))
    _refresh_pending(state)
    assert "stand_up" in _option_types(state)
    moved_state, _ = apply(state, MoveChoice(to=(3, 1)))
    assert moved_state.creatures["hero"].budget.movement_left_ft == 10
    stood_state, events = apply(state, SimpleChoice(type="stand_up"))
    assert stood_state.creatures["hero"].budget.movement_left_ft == 15
    assert stood_state.creatures["hero"].conditions == []
    assert ConditionRemoved(target="hero", condition="prone") in events
    assert "stand_up" not in _option_types(stood_state)


def test_stand_up_not_offered_without_enough_movement(arena: Arena) -> None:
    state, _ = arena(ROWS, DUEL, forced_rolls=[20, 1])
    state.creatures["hero"].conditions.append(ActiveCondition(condition="prone", source="test", expires="never"))
    state.creatures["hero"].budget.movement_left_ft = 10
    _refresh_pending(state)
    assert "stand_up" not in _option_types(state)


def test_incapacitated_actor_only_ends_turn(arena: Arena) -> None:
    state, _ = arena(ROWS, DUEL, forced_rolls=[20, 1])
    state.creatures["hero"].conditions.append(ActiveCondition(condition="unconscious", source="t", expires="never"))
    _refresh_pending(state)
    assert _option_types(state) == ["end_turn"]


def test_move_through_ally_but_not_enemy(arena: Arena) -> None:
    state, _ = arena(CORRIDOR, ALLY_CORRIDOR, forced_rolls=HERO_FIRST)
    preview = preview_move(state, "hero", (4, 1))
    assert (preview.path, preview.feet) == ([(2, 1), (3, 1), (4, 1)], 15)
    with pytest.raises(IllegalChoice):
        preview_move(state, "hero", (5, 1))
    state.creatures["wolf"].position = (3, 1)
    with pytest.raises(IllegalChoice):
        preview_move(state, "hero", (4, 1))


def test_dead_creatures_do_not_block(arena: Arena) -> None:
    state, _ = arena(CORRIDOR, ALLY_CORRIDOR, forced_rolls=HERO_FIRST)
    state.creatures["wolf"].position = (3, 1)
    state.creatures["wolf"].dead = True
    assert preview_move(state, "hero", (4, 1)).feet == 15


def test_cannot_end_on_ally(arena: Arena) -> None:
    state, _ = arena(CORRIDOR, ALLY_CORRIDOR, forced_rolls=HERO_FIRST)
    move = state.pending.options[0]  # type: ignore[union-attr]
    assert isinstance(move, MoveOption)
    assert "2,1" not in move.reachable
    assert "3,1" in move.reachable
    with pytest.raises(IllegalChoice):
        apply(state, MoveChoice(to=(2, 1)))


def test_preview_move_over_budget_raises(arena: Arena) -> None:
    state, _ = arena(ROWS, DUEL, forced_rolls=[20, 1])
    with pytest.raises(IllegalChoice):
        preview_move(state, "hero", (1, 1))
    state.creatures["hero"].budget.movement_left_ft = 10
    with pytest.raises(IllegalChoice):
        preview_move(state, "hero", (4, 1))


def test_preview_move_with_waypoint(arena: Arena) -> None:
    state, _ = arena(ROWS, DUEL, forced_rolls=[20, 1])
    direct = preview_move(state, "hero", (4, 1))
    detour = preview_move(state, "hero", (4, 1), via=[(2, 3)])
    assert direct.feet == 15
    assert detour.feet == 20
    assert (2, 3) in detour.path
    assert detour.provokes == []


def test_dead_creature_turn_is_skipped(arena: Arena) -> None:
    members = [*DUEL, ("b", "spare", "monster", "wolf", (6, 1))]
    state, _ = arena(ROWS, members, forced_rolls=[20, 10, 1])
    wolf = state.creatures["wolf"]
    wolf.dead = True
    wolf.budget.reaction_available = False
    state, events = apply(state, SimpleChoice(type="end_turn"))
    assert state.current_actor.id == "spare"
    assert TurnStarted(actor="wolf", round=1) not in events
    assert TurnEnded(actor="wolf") not in events
    assert [type(event) for event in events if isinstance(event, TurnEnded | TurnStarted)] == [TurnEnded, TurnStarted]
    assert state.creatures["wolf"].budget.reaction_available is True
    assert state.pending is not None
    assert state.pending.actor == "spare"


def test_option_costs(arena: Arena) -> None:
    adjacent = [("a", "hero", "character", "aria", (1, 1)), ("b", "wolf", "monster", "wolf", (2, 1))]
    state, _ = arena(ROWS, adjacent, forced_rolls=[20, 1])
    assert state.pending is not None
    hero = state.creatures["hero"]
    action_costs = {action.id: action.cost for action in hero.actions}
    seen = set()
    for option in state.pending.options:
        seen.add(option.type)
        if isinstance(option, MoveOption):
            assert option.cost == "movement"
        elif isinstance(option, AttackOption):
            assert option.cost == "action"
        elif isinstance(option, UseOption):
            assert option.cost == action_costs[option.action]
        elif option.type in {"dash", "disengage", "dodge"}:
            assert option.cost == "action"
        else:
            assert (option.type, option.cost) == ("end_turn", "free")
    assert {"move", "attack", "dash", "disengage", "dodge", "use", "end_turn"} <= seen
    uses = {option.action: option.cost for option in state.pending.options if isinstance(option, UseOption)}
    assert uses["second_wind"] == "bonus_action"


@pytest.mark.parametrize(("option_type", "cost"), list(SIMPLE_COSTS.items()))
def test_simple_option_cost(option_type: str, cost: str) -> None:
    assert SimpleOption(type=option_type, label="x").cost == cost  # type: ignore[arg-type]


def test_opportunity_option_is_reaction(arena: Arena) -> None:
    duel = [("a", "hero", "character", "aria", (3, 2)), ("b", "wolf", "monster", "wolf", (4, 2))]
    state, _ = arena(ROWS, duel, forced_rolls=[20, 1])
    state, _ = apply(state, MoveChoice(to=(1, 2)))
    assert state.pending is not None
    assert [option.cost for option in state.pending.options] == ["reaction", "free"]
    assert isinstance(state.pending.options[0], OpportunityAttackOption)
