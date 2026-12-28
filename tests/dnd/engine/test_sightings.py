from collections.abc import Callable

import pytest

from dnd.engine import apply, party_view
from dnd.engine.choices import MoveChoice, SimpleChoice
from dnd.engine.events import Event, Moved
from dnd.engine.sightings import update_sightings
from dnd.engine.state import GameState, Sighting, SummonInfo
from dnd.engine.view import SightingView
from dnd.engine.visibility import sees

Arena = Callable[..., tuple[GameState, list[Event]]]

# The pillar at (5, 2) hides (6, 2) and (7, 2) from a hero at (1, 2).
PILLAR_ROWS = ["#########", "#.......#", "#....#..#", "#.......#", "#########"]
HIDDEN: tuple[int, int] = (7, 2)
SEEN: tuple[int, int] = (3, 1)
HERO_FIRST = [20, 1]
WOLF_FIRST = [1, 20]


def _duel(arena: Arena, wolf_at: tuple[int, int], forced_rolls: list[int] = HERO_FIRST) -> GameState:
    state, _ = arena(
        PILLAR_ROWS,
        [("heroes", "hero", "character", "aria", (1, 2)), ("foes", "wolf", "monster", "wolf", wolf_at)],
        forced_rolls=forced_rolls,
    )
    return state


def test_parties_out_of_sight_have_no_contact(arena: Arena) -> None:
    state = _duel(arena, HIDDEN)
    view = party_view(state, "heroes")
    assert "wolf" not in {creature.id for creature in view.creatures}
    assert view.last_seen == []
    assert state.last_contact_round == 0


def test_visible_enemy_is_not_in_last_seen(arena: Arena) -> None:
    state = _duel(arena, SEEN)
    view = party_view(state, "heroes")
    assert "wolf" in {creature.id for creature in view.creatures}
    assert view.last_seen == []
    assert state.sightings["heroes"] == [Sighting(creature="wolf", cell=SEEN, round=1)]
    assert state.last_contact_round == 1


def test_sighting_kept_after_enemy_hides(arena: Arena) -> None:
    state = _duel(arena, SEEN)
    state.creatures["wolf"].position = HIDDEN
    update_sightings(state)
    assert party_view(state, "heroes").last_seen == [SightingView(creature="wolf", name="Wolf", cell=SEEN, round=1)]


def test_empty_sighting_is_dropped(arena: Arena) -> None:
    state = _duel(arena, SEEN)
    state.creatures["wolf"].position = HIDDEN
    update_sightings(state)
    state.creatures["hero"].position = (3, 2)  # next to the sighting; the pillar still hides the wolf
    update_sightings(state)
    assert party_view(state, "heroes").last_seen == []


def test_dead_enemy_sighting_is_dropped(arena: Arena) -> None:
    state = _duel(arena, SEEN)
    wolf = state.creatures["wolf"]
    wolf.hp, wolf.dead = 0, True
    update_sightings(state)
    assert state.sightings.get("heroes", []) == []


@pytest.mark.parametrize(
    ("hp", "dead", "contact"), [(5, False, True), (0, False, False), (0, True, False)], ids=["up", "downed", "dead"]
)
def test_contact_counts_conscious_enemies_only(arena: Arena, hp: int, dead: bool, contact: bool) -> None:
    state = _duel(arena, HIDDEN)
    state.round = 2
    wolf = state.creatures["wolf"]
    wolf.position, wolf.hp, wolf.dead = SEEN, hp, dead
    update_sightings(state)
    assert (state.last_contact_round == 2) is contact


def test_view_lists_only_unseen_sightings(arena: Arena) -> None:
    state = _duel(arena, SEEN)
    state.creatures["wolf"].position = HIDDEN
    update_sightings(state)
    assert party_view(state, "heroes", debug=True).last_seen == []


def test_update_sightings_is_idempotent(arena: Arena) -> None:
    state = _duel(arena, SEEN)
    state.creatures["wolf"].position = HIDDEN
    update_sightings(state)
    once = state.model_dump()
    update_sightings(state)
    assert state.model_dump() == once


def test_sighting_follows_enemy_until_it_leaves_sight(arena: Arena) -> None:
    state = _duel(arena, SEEN, forced_rolls=WOLF_FIRST)
    assert state.pending is not None
    assert state.pending.actor == "wolf"
    before = state.model_dump()
    moved, events = apply(state, MoveChoice(to=HIDDEN))
    assert state.model_dump() == before  # apply never touches its input
    path = next(event for event in events if isinstance(event, Moved)).path
    last_visible = [cell for cell in path if sees(moved, "heroes", cell)][-1]
    assert last_visible != SEEN
    assert party_view(moved, "heroes").last_seen == [
        SightingView(creature="wolf", name="Wolf", cell=last_visible, round=1)
    ]


def _add_summon(state: GameState, source_id: str, summon_id: str, at: tuple[int, int], *, sees: bool = True) -> None:
    source = state.creatures[source_id]
    info = SummonInfo(
        owner=source_id, spell="s", control="own_turn", targetable=True, sees=sees, blocks=True, can_attack=True
    )
    state.creatures[summon_id] = source.model_copy(deep=True, update={"id": summon_id, "position": at, "summon": info})


def test_visible_enemy_summon_is_no_contact_and_no_sighting(arena: Arena) -> None:
    state = _duel(arena, HIDDEN)
    _add_summon(state, "wolf", "wolf_summon", SEEN, sees=False)
    update_sightings(state)
    assert state.last_contact_round == 0
    assert state.sightings["heroes"] == []


def test_encounter_disengages_with_only_an_enemy_summon_in_sight(arena: Arena) -> None:
    state = _duel(arena, HIDDEN)
    _add_summon(state, "wolf", "wolf_summon", SEEN, sees=False)
    state.disengage_after_rounds = 1
    state.turn_order.append("wolf_summon")
    for _ in range(20):  # bounded: a regression must fail, not hang
        if state.outcome is not None:
            break
        state, _ = apply(state, SimpleChoice(type="end_turn"))
    assert state.outcome is not None
    assert state.outcome.result == "disengaged"


@pytest.mark.parametrize(("sees", "kept"), [(False, True), (True, False)])
def test_summon_without_sees_does_not_search_a_sighting(arena: Arena, sees: bool, kept: bool) -> None:
    state = _duel(arena, SEEN)
    state.creatures["wolf"].position = HIDDEN
    _add_summon(state, "hero", "pet", (3, 2), sees=sees)
    update_sightings(state)
    assert bool(state.sightings["heroes"]) is kept
