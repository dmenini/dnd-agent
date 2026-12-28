import pytest

from dnd.engine.apply import apply
from dnd.engine.choices import CastChoice, SimpleChoice
from dnd.engine.combat import take_damage
from dnd.engine.durations import add_condition, turn_boundary
from dnd.engine.events import ConcentrationEnded, Event, SummonEnded, TurnStarted
from dnd.engine.perception import party_events
from dnd.engine.state import ActiveCondition, ConditionEndPoint, GameState
from dnd.engine.view import party_view
from tests.dnd.engine.conftest import SPELL_ID, Summoner

FAILED_SAVE = 1
FIRST = f"wren.{SPELL_ID}.1"
SECOND = f"wren.{SPELL_ID}.2"


def _cast(summoner: Summoner, **fields: object) -> tuple[GameState, list[Event]]:
    state, _, _, _ = summoner(**fields)
    return apply(state, CastChoice(spell=SPELL_ID, slot=1))


def _ended(events: list[Event]) -> list[tuple[str, str]]:
    return [(event.summon, event.reason) for event in events if isinstance(event, SummonEnded)]


def _alive(state: GameState) -> list[str]:
    return [creature_id for creature_id, creature in state.creatures.items() if creature.summon and not creature.gone]


def test_rounds_expiry_removes_summon(summoner: Summoner) -> None:
    state, _ = _cast(summoner, until={"type": "rounds", "rounds": 1})
    state.round = 2
    events: list[Event] = []
    turn_boundary(state, state.creatures["wren"], "start", events)
    assert _ended(events) == [(FIRST, "expired")]
    summon = state.creatures[FIRST]
    assert (summon.gone, summon.dead, summon.conditions) == (True, True, [])
    assert state.creatures["wren"].concentration is None


def test_concentration_end_removes_all_summons(summoner: Summoner) -> None:
    state, _ = _cast(summoner, count=2)
    events: list[Event] = []
    state.dice.forced = [FAILED_SAVE]
    take_damage(state, state.creatures["wren"], 1, False, events, source=state.creatures["wolf"])
    assert sorted(_ended(events)) == [(FIRST, "concentration"), (SECOND, "concentration")]
    assert _alive(state) == []
    assert state.turn_order.count(FIRST) == state.turn_order.count(SECOND) == 1


def test_killing_one_of_two_wolves_keeps_concentration(summoner: Summoner) -> None:
    state, _ = _cast(summoner, count=2)
    events: list[Event] = []
    take_damage(state, state.creatures[FIRST], 999, False, events)
    assert _ended(events) == [(FIRST, "killed")]
    assert [event for event in events if isinstance(event, ConcentrationEnded)] == []
    assert state.creatures["wren"].concentration is not None
    assert _alive(state) == [SECOND]


def test_killing_last_wolf_ends_concentration(summoner: Summoner) -> None:
    state, _ = _cast(summoner, count=2)
    events: list[Event] = []
    take_damage(state, state.creatures[FIRST], 999, False, events)
    take_damage(state, state.creatures[SECOND], 999, False, events)
    endings = [event for event in events if isinstance(event, ConcentrationEnded)]
    assert [(event.actor, event.reason) for event in endings] == [("wren", "no_targets")]
    assert state.creatures["wren"].concentration is None


def test_summon_dies_at_zero_hp_without_death_saves(summoner: Summoner) -> None:
    state, _ = _cast(summoner)
    summon = state.creatures[FIRST]
    events: list[Event] = []
    take_damage(state, summon, summon.hp, False, events)
    assert (summon.dead, summon.gone, summon.hp) == (True, True, 0)
    assert summon.death_saves.failures == 0
    assert "unconscious" not in [active.condition for active in summon.conditions]


def test_familiar_survives_caster_unconscious(summoner: Summoner) -> None:
    state, _ = _cast(summoner, concentration=False, until={"type": "never"})
    wren = state.creatures["wren"]
    events: list[Event] = []
    take_damage(state, wren, wren.hp, False, events)
    assert wren.hp == 0
    assert _ended(events) == []
    assert _alive(state) == [FIRST]


def test_conjure_animals_ends_when_caster_incapacitated(summoner: Summoner) -> None:
    state, _ = _cast(summoner, count=2)
    events: list[Event] = []
    add_condition(state, state.creatures["wren"], ActiveCondition(condition="unconscious", source="test"), events)
    assert sorted(_ended(events)) == [(FIRST, "concentration"), (SECOND, "concentration")]
    assert [e.reason for e in events if isinstance(e, ConcentrationEnded)] == ["incapacitated"]


def test_condition_applied_by_gone_summon_still_expires(summoner: Summoner) -> None:
    state, _ = _cast(summoner, concentration=False, until={"type": "never"})
    wolf = state.creatures["wolf"]
    wolf.conditions.append(
        ActiveCondition(
            condition="prone", source="trip", caster=FIRST, end=ConditionEndPoint(of=FIRST, at="start", round=3)
        )
    )
    events: list[Event] = []
    take_damage(state, state.creatures[FIRST], 999, False, events)
    assert party_view(state, "foes", debug=True).creatures  # every id still resolves in the view
    assert party_view(state, "heroes").creatures
    state.round = 3
    turn_boundary(state, state.creatures[FIRST], "start", events)
    assert [active.condition for active in wolf.conditions] == []


@pytest.mark.parametrize("dead", [True, False], ids=["dead", "gone_only"])
def test_gone_summon_skipped_in_turn_loop(summoner: Summoner, dead: bool) -> None:
    state, _ = _cast(summoner)
    state.creatures[FIRST].gone = True
    state.creatures[FIRST].dead = dead
    state, events = apply(state, SimpleChoice(type="end_turn"))
    started = [event.actor for event in events if isinstance(event, TurnStarted)]
    assert FIRST not in started
    assert state.pending is not None
    assert state.pending.actor != FIRST


def test_summon_ended_is_hidden_from_a_party_that_does_not_see_it(summoner: Summoner) -> None:
    state, _ = _cast(summoner)
    before = state.model_copy(deep=True)
    events: list[Event] = []
    take_damage(state, state.creatures[FIRST], 999, False, events)
    assert any(isinstance(event, SummonEnded) for event in party_events(before, state, "heroes", events))
    walled = state.grid.__class__.from_rows(["#######", "#..#..#", "#..#..#", "#..#..#", "#######"])
    before.grid, state.grid = walled, walled
    assert not any(isinstance(event, SummonEnded) for event in party_events(before, state, "foes", events))


def test_commanded_summon_with_target_turn_end_does_not_crash(summoner: Summoner) -> None:
    state, _ = _cast(summoner, control="commanded", until={"type": "turn", "of": "target", "boundary": "end"})
    marker = state.creatures[FIRST].conditions[0]
    assert marker.end is not None
    assert marker.end.of == "wren"
    state.round = marker.end.round
    events: list[Event] = []
    turn_boundary(state, state.creatures["wren"], "end", events)
    assert _ended(events) == [(FIRST, "expired")]
