import json
from collections.abc import Callable
from typing import Any

import pytest

from dnd.engine.choices import PendingChoice, SimpleOption
from dnd.engine.state import ActiveCondition, Concentration, ConditionEndPoint, GameState, Outcome, Sighting
from dnd.engine.view import ConditionEnd, HealthState, SightingView, health_state, party_view

Arena = Callable[..., tuple[GameState, list]]

ROWS = ["#######", "#..#..#", "#######"]
ARIA = ("hero", "aria", "character", "aria", (1, 1))
BRAM = ("hero", "bram", "character", "bram", (4, 1))
WOLF = ("foe", "wolf", "monster", "wolf", (5, 1))


@pytest.mark.parametrize(
    ("hp", "max_hp", "dead", "health"),
    [
        (28, 28, False, "unhurt"),
        (20, 28, False, "hurt"),
        (14, 28, False, "bloodied"),
        (7, 28, False, "near_death"),
        (0, 28, False, "down"),
        (5, 28, True, "down"),
    ],
)
def test_health_state(hp: int, max_hp: int, dead: bool, health: HealthState) -> None:
    assert health_state(hp, max_hp, dead=dead) == health


def _foe_ids(view_creatures: list) -> list[str]:
    return [creature.id for creature in view_creatures if creature.party == "foe"]


def test_enemy_behind_wall_is_hidden(arena: Arena) -> None:
    state, _ = arena(ROWS, [ARIA, WOLF])
    view = party_view(state, "hero")
    assert _foe_ids(view.creatures) == []
    assert (1, 1) in view.visible_cells
    assert (5, 1) not in view.visible_cells
    assert view.walls == sorted(state.grid.walls, key=lambda cell: (cell[1], cell[0]))


def test_view_lists_concealed_cells_row_major_even_outside_sight(arena: Arena) -> None:
    rows = ["#######", "#..#,,#", "#,.#..#", "#######"]
    state, _ = arena(rows, [ARIA, WOLF])
    view = party_view(state, "hero")
    assert view.concealed == [(4, 1), (5, 1), (1, 2)]
    assert (4, 1) not in view.visible_cells


def test_fog_is_union_of_conscious_members(arena: Arena) -> None:
    state, _ = arena(ROWS, [ARIA, BRAM, WOLF])
    view = party_view(state, "hero")
    assert _foe_ids(view.creatures) == ["wolf"]
    assert view.visible_cells == sorted(view.visible_cells, key=lambda cell: (cell[1], cell[0]))


def test_unconscious_member_does_not_see(arena: Arena) -> None:
    state, _ = arena(ROWS, [ARIA, BRAM, WOLF])
    bram = state.creatures["bram"]
    bram.hp = 0
    bram.conditions.append(ActiveCondition(condition="unconscious", source="test"))
    view = party_view(state, "hero")
    assert _foe_ids(view.creatures) == []
    assert (4, 1) not in view.visible_cells
    own = {creature.id: creature for creature in view.creatures}
    assert own["bram"].health == "down"
    assert "prone" in own["bram"].conditions


def test_enemy_details_hidden_unless_debug(arena: Arena) -> None:
    state, _ = arena(ROWS, [ARIA, BRAM, WOLF])
    view = party_view(state, "hero")
    by_id = {creature.id: creature for creature in view.creatures}
    assert by_id["wolf"].details is None
    assert by_id["aria"].details is not None
    assert by_id["aria"].details.max_hp == state.creatures["aria"].max_hp
    assert by_id["aria"].details.attacks

    debug = party_view(party_state := arena(ROWS, [ARIA, WOLF])[0], "hero", debug=True)
    debug_by_id = {creature.id: creature for creature in debug.creatures}
    assert debug_by_id["wolf"].details is not None
    assert (5, 1) in debug.visible_cells
    assert len(debug.visible_cells) == len(list(_floor(party_state)))


def _floor(state: GameState) -> list[tuple[int, int]]:
    return [(x, y) for y in range(state.grid.height) for x in range(state.grid.width) if state.grid.is_floor((x, y))]


def test_pending_only_for_own_party(arena: Arena) -> None:
    state, _ = arena(ROWS, [ARIA, BRAM, WOLF])
    actor = state.creatures["bram"]
    state.pending = PendingChoice(
        actor=actor.id, kind="turn", options=[SimpleOption(type="end_turn", label="End", cost="free")]
    )
    own = party_view(state, actor.party)
    other_party = "foe" if actor.party == "hero" else "hero"
    other = party_view(state, other_party)
    assert own.pending is not None
    assert own.active_actor == actor.id
    assert other.pending is None
    assert other.active_actor == actor.id


def test_party_view_does_not_mutate_state_and_serializes(arena: Arena) -> None:
    state, _ = arena(ROWS, [ARIA, BRAM, WOLF])
    before = state.model_dump()
    view = party_view(state, "hero", debug=True)
    assert state.model_dump() == before
    json.loads(view.model_dump_json())


def test_hidden_pending_actor_is_not_revealed(arena: Arena) -> None:
    state, _ = arena(ROWS, [ARIA, WOLF])
    state.pending = PendingChoice(
        actor="wolf", kind="turn", options=[SimpleOption(type="end_turn", label="End", cost="free")]
    )
    assert party_view(state, "hero").active_actor is None
    assert party_view(state, "hero", debug=True).active_actor == "wolf"
    assert party_view(state, "foe").active_actor == "wolf"


def test_turn_order_hides_unseen_creatures(arena: Arena) -> None:
    state, _ = arena(ROWS, [ARIA, WOLF])
    view = party_view(state, "hero")
    assert view.turn_order == ["aria"]
    assert "wolf" not in view.turn_order
    assert view.active_actor in {None, "aria"}
    debug = party_view(state, "hero", debug=True)
    assert set(debug.turn_order) == {"aria", "wolf"}
    assert debug.turn_order == state.turn_order


def test_turn_order_keeps_initiative_order(arena: Arena) -> None:
    state, _ = arena(ROWS, [ARIA, BRAM, WOLF])
    view = party_view(state, "hero")
    assert view.turn_order == [cid for cid in state.turn_order if cid in {"aria", "bram", "wolf"}]


def test_own_details_carry_budget(arena: Arena) -> None:
    state, _ = arena(ROWS, [ARIA, BRAM, WOLF])
    view = party_view(state, "hero")
    by_id = {creature.id: creature for creature in view.creatures}
    own = by_id["aria"].details
    assert own is not None
    assert own.budget == state.creatures["aria"].budget
    assert by_id["wolf"].details is None


def test_last_seen_has_names(arena: Arena) -> None:
    state, _ = arena(ROWS, [ARIA, WOLF])
    state.sightings["hero"] = [Sighting(creature="wolf", cell=(5, 1), round=1)]
    view = party_view(state, "hero")
    assert view.last_seen == [SightingView(creature="wolf", name=state.creatures["wolf"].name, cell=(5, 1), round=1)]


def test_debug_view_has_party_sight(arena: Arena) -> None:
    state, _ = arena(ROWS, [ARIA, WOLF])
    plain = party_view(state, "hero")
    assert plain.party_visible_cells is None
    assert plain.debug is False
    debug = party_view(state, "hero", debug=True)
    assert debug.debug is True
    assert debug.visible_cells == _floor(state)
    assert debug.party_visible_cells == plain.visible_cells


def _bless(state: GameState, creature_id: str, **ends: Any) -> None:
    creature = state.creatures[creature_id]
    creature.conditions.append(ActiveCondition(condition="blessed", source="bless", caster="aria", **ends))


def test_party_view_leaves_state_alone(arena: Arena) -> None:
    state, _ = arena(ROWS, [ARIA, BRAM, WOLF])
    _bless(state, "aria")
    _bless(state, "wolf")
    before = state.model_dump()
    view = party_view(state, "hero")
    party_view(state, "hero", debug=True)
    assert state.model_dump() == before
    assert view.pending is not None
    assert view.pending is not state.pending


def test_own_condition_ends_are_shown_enemy_ids_only(arena: Arena) -> None:
    state, _ = arena(ROWS, [ARIA, BRAM, WOLF])
    _bless(state, "aria", end=ConditionEndPoint(of="aria", at="end", round=3), concentration=True)
    state.creatures["aria"].concentration = Concentration(spell="bless", ends_round=3)
    _bless(state, "wolf", end=ConditionEndPoint(of="aria", at="end", round=3), concentration=True)
    state.creatures["wolf"].concentration = Concentration(spell="bless", ends_round=3)
    creatures = {creature.id: creature for creature in party_view(state, "hero").creatures}
    own = creatures["aria"].details
    assert own is not None
    assert own.condition_ends == [
        ConditionEnd(condition="blessed", end=ConditionEndPoint(of="aria", at="end", round=3), concentration=True)
    ]
    assert own.concentration == Concentration(spell="bless", ends_round=3)
    assert creatures["wolf"].conditions == ["blessed"]
    assert creatures["wolf"].details is None


@pytest.mark.parametrize(
    ("caster", "shown"),
    [
        (
            "aria",
            ConditionEnd(condition="held", end=ConditionEndPoint(of="aria", at="start", round=4), concentration=True),
        ),
        ("wolf", ConditionEnd(condition="held", end=None, concentration=False)),
    ],
)
def test_condition_end_hides_what_an_enemy_applied(arena: Arena, caster: str, shown: ConditionEnd) -> None:
    state, _ = arena(ROWS, [ARIA, BRAM, WOLF])
    state.creatures["bram"].conditions.append(
        ActiveCondition(
            condition="held",
            source="hold",
            caster=caster,
            end=ConditionEndPoint(of=caster, at="start", round=4),
            concentration=True,
        )
    )
    creatures = {creature.id: creature for creature in party_view(state, "hero").creatures}
    details = creatures["bram"].details
    assert details is not None
    assert details.condition_ends == [shown]
    debug = {creature.id: creature for creature in party_view(state, "hero", debug=True).creatures}
    assert debug["bram"].details is not None
    assert debug["bram"].details.condition_ends[0].end == ConditionEndPoint(of=caster, at="start", round=4)


def test_details_carry_the_maximum_resources_after_spending(arena: Arena) -> None:
    state, _ = arena(ROWS, [("hero", "wren", "character", "wren", (1, 1)), WOLF])
    wren = state.creatures["wren"]
    full = dict(wren.resources)
    wren.resources["spell_slot_1"] = 0
    view = party_view(state, "hero")
    own = {creature.id: creature for creature in view.creatures}["wren"].details
    assert own is not None
    assert own.resources["spell_slot_1"] == 0
    assert own.resources_max == full
    assert own.resources_max["spell_slot_1"] > 0


def test_decisive_outcome_shows_the_whole_board_without_enemy_stats(arena: Arena) -> None:
    state, _ = arena(ROWS, [ARIA, WOLF])
    state.creatures["aria"].hp = 0
    state.sightings["hero"] = [Sighting(creature="wolf", cell=(5, 1), round=1)]
    state.outcome = Outcome(winner="foe", round=1)
    view = party_view(state, "hero")
    assert _foe_ids(view.creatures) == ["wolf"]
    assert view.visible_cells == _floor(state)
    assert view.last_seen == []
    by_id = {creature.id: creature for creature in view.creatures}
    assert by_id["wolf"].details is None
    assert view.party_visible_cells is None


def test_disengaged_outcome_keeps_the_fog(arena: Arena) -> None:
    state, _ = arena(ROWS, [ARIA, WOLF])
    state.outcome = Outcome(result="disengaged", winner=None, round=4)
    view = party_view(state, "hero")
    assert _foe_ids(view.creatures) == []
    assert (5, 1) not in view.visible_cells


def test_fight_in_progress_keeps_the_fog_when_no_hero_is_conscious(arena: Arena) -> None:
    state, _ = arena(ROWS, [ARIA, WOLF])
    state.creatures["aria"].hp = 0
    view = party_view(state, "hero")
    assert _foe_ids(view.creatures) == []
