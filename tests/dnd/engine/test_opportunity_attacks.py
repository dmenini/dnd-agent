from collections.abc import Callable

import pytest

from dnd.engine import apply, preview_move
from dnd.engine.choices import (
    MoveChoice,
    MoveOption,
    OpportunityAttackChoice,
    OpportunityAttackOption,
    SimpleChoice,
    SimpleOption,
)
from dnd.engine.events import AttackRolled, CreatureDowned, Event, Moved, ReactionOffered, TurnEnded, TurnStarted
from dnd.engine.state import GameState, MoveInProgress

Arena = Callable[..., tuple[GameState, list[Event]]]

ROWS = ["########", "#......#", "#......#", "#......#", "########"]
HERO_FIRST = [20, 1]
WIDE = ["############", "#..........#", "#..........#", "#..........#", "############"]
ROOM = ["#########", "#.......#", "#.......#", "#.......#", "#.......#", "#.......#", "#########"]


def _duel(hero_at: tuple[int, int], wolf_at: tuple[int, int]) -> list[tuple[str, str, str, str, tuple[int, int]]]:
    return [("a", "hero", "character", "aria", hero_at), ("b", "wolf", "monster", "wolf", wolf_at)]


def _moves(events: list[Event]) -> list[tuple[list[tuple[int, int]], int]]:
    return [(event.path, event.feet) for event in events if isinstance(event, Moved)]


def test_leaving_reach_offers_reaction(arena: Arena) -> None:
    state, _ = arena(ROWS, _duel((3, 2), (4, 2)), forced_rolls=HERO_FIRST)
    path = preview_move(state, "hero", (1, 2)).path
    state, events = apply(state, MoveChoice(to=(1, 2)))
    assert state.pending is not None
    assert (state.pending.kind, state.pending.actor) == ("reaction", "wolf")
    assert state.pending.options == [
        OpportunityAttackOption(label="Opportunity attack with Bite against Aria", attack="bite", target="hero"),
        SimpleOption(type="decline", label="Decline"),
    ]
    assert ReactionOffered(actor="wolf", trigger="opportunity_attack", against="hero") in events
    assert state.creatures["hero"].position == (3, 2)
    assert state.creatures["hero"].budget.movement_left_ft == 30
    assert state.move_in_progress == MoveInProgress(
        actor="hero", remaining=path, cost_per_step=[5, 5], offered=["wolf"]
    )
    assert _moves(events) == []


def test_opportunity_attack_resolves_then_movement_continues(arena: Arena) -> None:
    state, _ = arena(ROWS, _duel((3, 2), (4, 2)), forced_rolls=[*HERO_FIRST, 2])
    path = preview_move(state, "hero", (1, 2)).path
    state, _ = apply(state, MoveChoice(to=(1, 2)))
    state, events = apply(state, OpportunityAttackChoice(attack="bite", target="hero"))
    rolled = [event for event in events if isinstance(event, AttackRolled)]
    assert [(r.actor, r.target, r.hit) for r in rolled] == [("wolf", "hero", False)]
    assert state.creatures["wolf"].budget.reaction_available is False
    assert _moves(events) == [(path, 10)]
    assert state.move_in_progress is None
    assert state.pending is not None
    assert (state.pending.kind, state.pending.actor) == ("turn", "hero")


def test_disengage_prevents_reaction(arena: Arena) -> None:
    state, _ = arena(ROWS, _duel((3, 2), (4, 2)), forced_rolls=HERO_FIRST)
    state, _ = apply(state, SimpleChoice(type="disengage"))
    assert preview_move(state, "hero", (1, 2)).provokes == []
    state, events = apply(state, MoveChoice(to=(1, 2)))
    assert not any(isinstance(event, ReactionOffered) for event in events)
    assert state.creatures["hero"].position == (1, 2)
    assert state.pending is not None
    assert state.pending.kind == "turn"


def test_reaction_used_once_per_round(arena: Arena) -> None:
    state, _ = arena(ROWS, _duel((3, 2), (4, 2)), forced_rolls=[*HERO_FIRST, 2])
    state, _ = apply(state, MoveChoice(to=(2, 2)))
    state, _ = apply(state, OpportunityAttackChoice(attack="bite", target="hero"))
    state, _ = apply(state, MoveChoice(to=(3, 2)))
    assert preview_move(state, "hero", (2, 2)).provokes == []
    state, events = apply(state, MoveChoice(to=(2, 2)))
    assert not any(isinstance(event, ReactionOffered) for event in events)
    assert state.creatures["hero"].position == (2, 2)
    state, _ = apply(state, SimpleChoice(type="end_turn"))
    assert state.creatures["wolf"].budget.reaction_available is True


def test_decline_continues_movement(arena: Arena) -> None:
    state, _ = arena(ROWS, _duel((4, 1), (4, 2)), forced_rolls=HERO_FIRST)
    state, events = apply(state, MoveChoice(to=(2, 1)))
    first_step = state.creatures["hero"].position
    assert _moves(events) == [([first_step], 5)]
    assert state.pending is not None
    assert state.pending.kind == "reaction"
    state, events = apply(state, SimpleChoice(type="decline"))
    assert _moves(events) == [([(2, 1)], 5)]
    hero = state.creatures["hero"]
    assert (hero.position, hero.budget.movement_left_ft) == ((2, 1), 20)
    assert state.creatures["wolf"].budget.reaction_available is True
    assert state.pending is not None
    assert (state.pending.kind, state.pending.actor) == ("turn", "hero")


def test_two_provokers_on_one_step_offered_in_id_order(arena: Arena) -> None:
    members = [
        ("a", "hero", "character", "aria", (2, 2)),
        ("b", "zed", "monster", "wolf", (3, 1)),
        ("b", "alpha", "monster", "wolf", (3, 3)),
    ]
    state, _ = arena(ROWS, members, forced_rolls=[20, 1, 1])
    state, _ = apply(state, MoveChoice(to=(1, 2)))
    assert state.pending is not None
    assert state.pending.actor == "alpha"
    state, events = apply(state, SimpleChoice(type="decline"))
    assert state.pending is not None
    assert (state.pending.kind, state.pending.actor) == ("reaction", "zed")
    assert _moves(events) == []
    state, events = apply(state, SimpleChoice(type="decline"))
    assert _moves(events) == [([(1, 2)], 5)]


def test_knocked_prone_mid_move_pays_double_for_remaining_steps(arena: Arena) -> None:
    state, _ = arena(ROWS, _duel((3, 2), (4, 2)), forced_rolls=[*HERO_FIRST, 15, 1, 1, 2])
    state, _ = apply(state, MoveChoice(to=(1, 2)))
    state, _ = apply(state, OpportunityAttackChoice(attack="bite", target="hero"))
    hero = state.creatures["hero"]
    assert "prone" in [c.condition for c in hero.conditions]
    assert (hero.position, hero.budget.movement_left_ft) == ((1, 2), 10)


def test_preview_move_lists_provokers_and_path_avoids_them(arena: Arena) -> None:
    members = [
        ("a", "hero", "character", "aria", (1, 2)),
        ("b", "zed", "monster", "wolf", (3, 1)),
        ("b", "alpha", "monster", "wolf", (6, 1)),
    ]
    state, _ = arena(WIDE, members, forced_rolls=[20, 1, 1])
    state.creatures["hero"].budget.movement_left_ft = 60
    avoiding = preview_move(state, "hero", (9, 2))
    assert avoiding.provokes == []
    assert avoiding.feet == 40
    forced = preview_move(state, "hero", (9, 2), via=[(4, 2), (7, 2)])
    assert forced.provokes == ["zed", "alpha"]


def test_zero_provocation_detour_beats_shorter_provoking_route(arena: Arena) -> None:
    state, _ = arena(ROOM, _duel((1, 1), (3, 2)), forced_rolls=HERO_FIRST)
    state.creatures["hero"].budget.movement_left_ft = 60
    direct = preview_move(state, "hero", (5, 1), via=[(3, 1)])
    assert (direct.feet, direct.provokes) == (20, ["wolf"])
    detour = preview_move(state, "hero", (5, 1))
    assert detour.provokes == []
    assert detour.feet > direct.feet


def test_opportunity_attack_drop_stops_movement(arena: Arena) -> None:
    members = [
        ("a", "guard", "monster", "bandit", (1, 2)),
        ("b", "wolf", "monster", "wolf", (2, 2)),
        ("b", "spare", "monster", "wolf", (6, 3)),
    ]
    state, _ = arena(ROWS, members, forced_rolls=[3, 20, 1, 15, 3])
    state.creatures["wolf"].hp = 1
    state, _ = apply(state, MoveChoice(to=(5, 2)))
    assert state.pending is not None
    assert state.pending.actor == "guard"
    state, events = apply(state, OpportunityAttackChoice(attack="scimitar", target="wolf"))
    wolf = state.creatures["wolf"]
    assert (wolf.dead, wolf.position) == (True, (2, 2))
    assert CreatureDowned(target="wolf", dead=True) in events
    assert state.move_in_progress is None
    assert _moves(events) == []
    assert TurnStarted(actor="guard", round=1) in events
    assert state.pending is not None
    assert (state.pending.kind, state.pending.actor) == ("turn", "guard")


def test_opportunity_attack_dropping_pc_mover_ends_its_turn(arena: Arena) -> None:
    members = [
        ("a", "hero", "character", "aria", (3, 2)),
        ("a", "friend", "character", "bram", (1, 1)),
        ("b", "wolf", "monster", "wolf", (4, 2)),
    ]
    state, _ = arena(ROWS, members, forced_rolls=[20, 1, 1, 15, 1, 1, 1])
    state.creatures["hero"].hp = 1
    state, _ = apply(state, MoveChoice(to=(1, 2)))
    state, events = apply(state, OpportunityAttackChoice(attack="bite", target="hero"))
    hero = state.creatures["hero"]
    assert (hero.hp, hero.dead, hero.position) == (0, False, (3, 2))
    assert "unconscious" in [c.condition for c in hero.conditions]
    assert CreatureDowned(target="hero", dead=False) in events
    assert state.move_in_progress is None
    assert _moves(events) == []
    assert TurnEnded(actor="hero") in events
    assert state.pending is not None
    assert (state.pending.kind, state.pending.actor) == ("turn", "friend")


def test_prone_mover_stops_before_ally_cell_it_cannot_pass(arena: Arena) -> None:
    corridor = ["########", "#......#", "########"]
    members = [
        ("a", "hero", "character", "aria", (5, 1)),
        ("a", "friend", "character", "bram", (2, 1)),
        ("b", "wolf", "monster", "wolf", (6, 1)),
    ]
    state, _ = arena(corridor, members, forced_rolls=[20, 1, 1, 15, 1, 1, 2])
    state, _ = apply(state, MoveChoice(to=(1, 1)))
    assert state.pending is not None
    assert state.pending.actor == "wolf"
    state, events = apply(state, OpportunityAttackChoice(attack="bite", target="hero"))
    hero = state.creatures["hero"]
    assert "prone" in [c.condition for c in hero.conditions]
    assert (hero.position, hero.budget.movement_left_ft) == ((3, 1), 10)
    assert _moves(events) == [([(4, 1), (3, 1)], 20)]
    assert state.move_in_progress is None


def test_provoking_route_used_when_detour_exceeds_budget(arena: Arena) -> None:
    state, _ = arena(ROOM, _duel((1, 1), (3, 2)), forced_rolls=HERO_FIRST)
    preview = preview_move(state, "hero", (5, 1))
    assert (preview.feet, preview.provokes) == (20, ["wolf"])
    state, _ = apply(state, MoveChoice(to=(5, 1)))
    assert state.pending is not None
    assert state.pending.actor == "wolf"


@pytest.mark.parametrize(
    ("rows", "members"),
    [
        (ROOM, [("a", "hero", "character", "aria", (1, 1)), ("b", "wolf", "monster", "wolf", (3, 2))]),
        (ROWS, [("a", "hero", "character", "aria", (3, 2)), ("b", "wolf", "monster", "wolf", (4, 2))]),
        (
            WIDE,
            [
                ("a", "hero", "character", "aria", (1, 2)),
                ("b", "zed", "monster", "wolf", (3, 1)),
                ("b", "alpha", "monster", "wolf", (6, 1)),
                ("a", "friend", "character", "bram", (2, 3)),
            ],
        ),
    ],
)
def test_every_reachable_cell_can_be_previewed(
    arena: Arena, rows: list[str], members: list[tuple[str, str, str, str, tuple[int, int]]]
) -> None:
    state, _ = arena(rows, members, forced_rolls=[20] + [1] * (len(members) - 1))
    assert state.pending is not None
    assert state.pending.actor == "hero"
    move = next(option for option in state.pending.options if isinstance(option, MoveOption))
    for key, feet in move.reachable.items():
        x, y = (int(part) for part in key.split(","))
        assert preview_move(state, "hero", (x, y)).feet <= state.creatures["hero"].budget.movement_left_ft
        assert feet <= state.creatures["hero"].budget.movement_left_ft
