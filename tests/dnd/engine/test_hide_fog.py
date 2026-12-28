from collections.abc import Callable

import pytest

from dnd.content import ContentDB
from dnd.engine import apply, new_game
from dnd.engine.choices import AttackChoice, AttackOption, CastOption, MoveChoice, SimpleChoice
from dnd.engine.combat import take_damage
from dnd.engine.durations import add_condition
from dnd.engine.events import AttackRolled, ConditionAdded, ConditionRemoved, Event, Moved
from dnd.engine.options import attack_options, turn_options
from dnd.engine.perception import party_events
from dnd.engine.predicates import condition_ids
from dnd.engine.state import ActiveCondition, GameState
from dnd.engine.stealth import is_hidden
from dnd.engine.view import party_view
from tests.dnd.engine.conftest import FOUND_ROLL, NEVER_FOUND_DC, Hider

OPEN_ROWS = ["#########", "#.......#", "#.......#", "#########"]
HERO_FIRST = [20, 1]
TICKS_PAST_DISENGAGE = 12
PAIR = [("heroes", "bram", "character", "bram", (1, 1)), ("raiders", "wolf", "monster", "wolf", (5, 1))]
WIZARD_PAIR = [("heroes", "wren", "character", "wren", (1, 1)), ("raiders", "wolf", "monster", "wolf", (3, 1))]
TRIO = [*PAIR, ("raiders", "second_wolf", "monster", "wolf", (5, 2))]


@pytest.fixture
def fog_game(arena_content: Callable[..., ContentDB]) -> Callable[..., GameState]:
    def build(members: list[tuple[str, str, str, str, tuple[int, int]]], rounds: int = 3) -> GameState:
        content = arena_content(OPEN_ROWS, members, disengage_after_rounds=rounds)
        state, _ = new_game(content, "arena", 1, forced_rolls=[*HERO_FIRST, 1])
        return state

    return build


def _listed(state: GameState, party: str, creature_id: str, *, debug: bool = False) -> bool:
    return any(creature.id == creature_id for creature in party_view(state, party, debug=debug).creatures)


def test_hidden_creature_missing_from_enemy_view(fog_game: Callable[..., GameState], hidden: Hider) -> None:
    state = fog_game(PAIR)
    assert _listed(state, "raiders", "bram")
    hidden(state, "bram", NEVER_FOUND_DC)
    assert not _listed(state, "raiders", "bram")
    assert _listed(state, "heroes", "bram")
    assert _listed(state, "raiders", "bram", debug=True)
    assert (5, 1) in party_view(state, "heroes").visible_cells


def test_last_seen_keeps_cell_of_hidden_enemy(fog_game: Callable[..., GameState], hidden: Hider) -> None:
    state = fog_game(PAIR)
    assert [sighting.creature for sighting in party_view(state, "heroes").last_seen] == []
    hidden(state, "wolf", NEVER_FOUND_DC)
    state, _ = apply(state, SimpleChoice(type="end_turn"))
    view = party_view(state, "heroes")
    assert [(sighting.creature, sighting.cell) for sighting in view.last_seen] == [("wolf", (5, 1))]
    assert not _listed(state, "heroes", "wolf")


def test_enemy_options_exclude_hidden_target(fog_game: Callable[..., GameState], hidden: Hider) -> None:
    state = fog_game(PAIR)
    bram = state.creatures["bram"]
    assert any(
        isinstance(option, AttackOption) and option.targets == ["wolf"] for option in attack_options(state, bram)
    )
    hidden(state, "wolf", NEVER_FOUND_DC)
    assert attack_options(state, bram) == []


def test_single_target_spell_skips_hidden_but_area_spell_hits(
    fog_game: Callable[..., GameState], hidden: Hider
) -> None:
    state = fog_game(WIZARD_PAIR)
    assert state.pending is not None
    casts = {option.spell: option for option in state.pending.options if isinstance(option, CastOption)}
    assert casts["fire_bolt"].targets == ["wolf"]
    hidden(state, "wolf", NEVER_FOUND_DC)
    options = turn_options(state, state.creatures["wren"])
    casts = {option.spell: option for option in options if isinstance(option, CastOption)}
    assert "fire_bolt" not in casts
    assert "thunderwave" in casts


def test_hidden_mover_provokes_no_opportunity_attack(fog_game: Callable[..., GameState], hidden: Hider) -> None:
    state = fog_game([("heroes", "bram", "character", "bram", (2, 1)), ("raiders", "wolf", "monster", "wolf", (3, 1))])
    hidden(state, "bram", NEVER_FOUND_DC)
    state, events = apply(state, MoveChoice(to=(1, 2)))
    assert state.pending is not None
    assert state.pending.kind != "reaction"
    assert state.creatures["bram"].position == (1, 2)
    assert any(isinstance(event, Moved) for event in events)


def test_events_hidden_from_enemy(fog_game: Callable[..., GameState]) -> None:
    state = fog_game(PAIR)
    # Hiding this step: the enemy hears nothing of the new condition.
    hiding = state.model_copy(deep=True)
    hide_events: list[Event] = []
    add_condition(
        hiding,
        hiding.creatures["bram"],
        ActiveCondition(condition="hidden", source="bram", stealth_dc=NEVER_FOUND_DC),
        hide_events,
    )
    assert any(isinstance(event, ConditionAdded) for event in hide_events)
    assert party_events(state, hiding, "raiders", hide_events) == []
    assert party_events(state, hiding, "heroes", hide_events) == hide_events
    # Staying hidden while moving: the enemy perceives no `Moved`.
    after, move_events = apply(hiding, MoveChoice(to=(2, 1)))
    assert any(isinstance(event, Moved) for event in move_events)
    assert [event for event in party_events(hiding, after, "raiders", move_events) if isinstance(event, Moved)] == []


def test_attack_that_reveals_is_still_perceived(fog_game: Callable[..., GameState], hidden: Hider) -> None:
    state = fog_game(PAIR)
    hidden(state, "bram", NEVER_FOUND_DC)
    state.dice.forced.extend([FOUND_ROLL, 1])
    after, events = apply(state, AttackChoice(attack="longbow", target="wolf"))
    assert not is_hidden(after.creatures["bram"])
    seen = party_events(state, after, "raiders", events)
    assert any(isinstance(event, AttackRolled) for event in seen)
    assert not any(isinstance(event, ConditionRemoved) and event.condition == "hidden" for event in seen)


def test_surviving_damage_reveals(fog_game: Callable[..., GameState], hidden: Hider) -> None:
    state = fog_game(PAIR)
    hidden(state, "bram", NEVER_FOUND_DC)
    bram = state.creatures["bram"]
    take_damage(state, bram, 1, False, [])
    assert bram.hp > 0
    assert "hidden" not in condition_ids(state, bram)


def test_damage_reveals_and_downed_is_not_hidden(fog_game: Callable[..., GameState], hidden: Hider) -> None:
    state = fog_game(PAIR)
    hidden(state, "bram", NEVER_FOUND_DC)
    state.creatures["bram"].hp = 1
    events: list[Event] = []
    take_damage(state, state.creatures["bram"], 5, False, events)
    bram = state.creatures["bram"]
    assert bram.hp == 0
    assert "hidden" not in condition_ids(state, bram)
    assert not is_hidden(bram)
    assert _listed(state, "raiders", "bram")


def test_live_fight_does_not_disengage_when_one_enemy_hides(fog_game: Callable[..., GameState], hidden: Hider) -> None:
    state = fog_game(TRIO, rounds=1)
    hidden(state, "wolf", NEVER_FOUND_DC)
    for _ in range(TICKS_PAST_DISENGAGE):
        assert state.pending is not None
        state, _ = apply(state, SimpleChoice(type="end_turn"))
    assert state.outcome is None
    assert not _listed(state, "heroes", "wolf")
    assert _listed(state, "heroes", "second_wolf")
