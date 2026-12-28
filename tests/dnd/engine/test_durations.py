from collections.abc import Callable

import pytest
from pytest_mock import MockerFixture

from dnd.content import ApplyConditionEffect, RemoveConditionEffect, RepeatSave, RoundsUntil, SaveEffect
from dnd.engine import apply
from dnd.engine.abilities import variables_for
from dnd.engine.choices import AimChoice, AttackChoice, CastChoice, SimpleChoice
from dnd.engine.combat import apply_effects
from dnd.engine.durations import (
    _remove_instances,
    add_condition,
    end_point,
    instance_for,
    remove_conditions,
    turn_boundary,
)
from dnd.engine.events import ConditionAdded, ConditionRemoved, Event, SavingThrowRolled, TurnEnded
from dnd.engine.state import ActiveCondition, ActiveRepeatSave, ConditionEndPoint, GameState

Arena = Callable[..., tuple[GameState, list[Event]]]

ROWS = ["########", "#......#", "########"]
TRIO = [
    ("a", "a", "character", "aria", (1, 1)),
    ("a", "b", "character", "bram", (2, 1)),
    ("b", "c", "monster", "wolf", (6, 1)),
]
A_B_C = [20, 15, 1]


@pytest.fixture
def state(arena: Arena) -> GameState:
    built, _ = arena(ROWS, TRIO, forced_rolls=A_B_C)
    assert built.turn_order == ["a", "b", "c"]
    return built


@pytest.mark.parametrize(
    ("current", "of", "expected_round"),
    [
        (0, "a", 2),  # own next turn, never this one
        (0, "c", 1),  # c still acts this round
        (1, "a", 2),  # a already acted
    ],
)
def test_end_point(state: GameState, current: int, of: str, expected_round: int) -> None:
    state.turn_index = current
    assert end_point(state, of) == expected_round


def test_rounds_end_at_the_casters_start(state: GameState) -> None:
    instance = instance_for(
        state,
        RoundsUntil(type="rounds", rounds=10),
        condition="blessed",
        source="spell",
        caster=state.creatures["a"],
        target=state.creatures["b"],
    )
    assert instance.end == ConditionEndPoint(of="a", at="start", round=11)


def test_dodge_ends_at_start_of_own_next_turn(state: GameState) -> None:
    state, _ = apply(state, SimpleChoice(type="dodge"))
    (dodging,) = state.creatures["a"].conditions
    assert dodging.end == ConditionEndPoint(of="a", at="start", round=2)


def test_turn_boundary_removes_only_matching_instances(state: GameState) -> None:
    holder = state.creatures["b"]
    holder.conditions = [
        ActiveCondition(condition="x", source="s", end=ConditionEndPoint(of="a", at="start", round=1)),
        ActiveCondition(condition="y", source="s", end=ConditionEndPoint(of="a", at="end", round=1)),
        ActiveCondition(condition="z", source="s", end=ConditionEndPoint(of="c", at="start", round=1)),
    ]
    events: list[Event] = []
    turn_boundary(state, state.creatures["a"], "start", events)
    assert [c.condition for c in holder.conditions] == ["y", "z"]
    assert events == [ConditionRemoved(target="b", condition="x")]


def _end_turn_of_a_then_b(state: GameState) -> tuple[GameState, list[Event]]:
    state.creatures["b"].conditions = [
        ActiveCondition(condition="x", source="s", end=ConditionEndPoint(of="b", at="end", round=1))
    ]
    return apply(state, SimpleChoice(type="end_turn"))


def test_boundaries_run_on_a_death_save_turn(state: GameState) -> None:
    state.creatures["b"].hp = 0
    state, events = _end_turn_of_a_then_b(state)
    assert all(c.condition != "x" for c in state.creatures["b"].conditions)
    assert ConditionRemoved(target="b", condition="x") in events


@pytest.mark.parametrize("skipped_by", ["dead", "stable"])
def test_boundaries_run_on_turns_that_are_skipped(state: GameState, skipped_by: str) -> None:
    holder = state.creatures["b"]
    holder.hp = 0
    if skipped_by == "dead":
        holder.dead = True
    else:
        holder.death_saves.stable = True
    state, events = _end_turn_of_a_then_b(state)
    assert all(c.condition != "x" for c in state.creatures["b"].conditions)
    assert ConditionRemoved(target="b", condition="x") in events
    assert TurnEnded(actor="b") not in events


def test_end_boundary_runs_before_turn_ended_when_the_actor_does_not_choose(state: GameState) -> None:
    state.creatures["b"].hp = 0
    state, events = _end_turn_of_a_then_b(state)
    removed = events.index(ConditionRemoved(target="b", condition="x"))
    ended = events.index(TurnEnded(actor="b"))
    assert removed < ended


def test_removing_one_of_two_equal_instances_keeps_the_twin(state: GameState) -> None:
    holder = state.creatures["b"]
    first = ActiveCondition(condition="x", source="s", end=ConditionEndPoint(of="a", at="start", round=1))
    twin = first.model_copy()
    assert first == twin
    holder.conditions = [first, twin]
    events: list[Event] = []
    _remove_instances(state, holder, [first], events)
    assert len(holder.conditions) == 1
    assert holder.conditions[0] is twin
    assert events == []  # the id is still in effect through the twin


def _paralysis(caster: str, source: str, *, ends_round: int | None = None) -> ActiveCondition:
    return ActiveCondition(
        condition="paralyzed",
        source=source,
        caster=caster,
        repeat_save=ActiveRepeatSave(ability="con", at="end", dc=10),
        end=ConditionEndPoint(of="c", at="end", round=ends_round) if ends_round else None,
    )


def test_same_source_refreshes_without_event(state: GameState) -> None:
    target = state.creatures["c"]
    events: list[Event] = []
    add_condition(state, target, _paralysis("a", "hold", ends_round=2), events)
    add_condition(state, target, _paralysis("a", "hold", ends_round=5), events)
    (only,) = target.conditions
    assert only.end is not None
    assert only.end.round == 5
    assert events == [ConditionAdded(target="c", condition="paralyzed")]


def test_two_sources_keep_separate_instances(arena: Arena) -> None:
    state, _ = arena(ROWS, TRIO, forced_rolls=[*A_B_C, 20, 1, 20])
    target = state.creatures["c"]
    events: list[Event] = []
    add_condition(state, target, _paralysis("a", "hold_a"), events)
    add_condition(state, target, _paralysis("b", "hold_b"), events)
    assert events == [ConditionAdded(target="c", condition="paralyzed")]
    turn_boundary(state, target, "end", events)  # saves 20 (first holds ends), 1 (second holds)
    assert [c.source for c in target.conditions] == ["hold_b"]
    assert ConditionRemoved(target="c", condition="paralyzed") not in events
    turn_boundary(state, target, "end", events)
    assert target.conditions == []
    assert events.count(ConditionRemoved(target="c", condition="paralyzed")) == 1


def test_paralyzed_creature_repeats_its_save(arena: Arena) -> None:
    state, _ = arena(ROWS, TRIO, forced_rolls=[*A_B_C, 15])
    target = state.creatures["c"]
    target.conditions = [_paralysis("a", "hold")]
    events: list[Event] = []
    turn_boundary(state, target, "end", events)
    (save,) = [event for event in events if isinstance(event, SavingThrowRolled)]
    assert (save.purpose, save.ability, save.dc, save.success) == ("repeat", "con", 10, True)
    assert target.conditions == []
    assert events[-1] == ConditionRemoved(target="c", condition="paralyzed")


def test_repeat_save_waits_for_its_boundary(arena: Arena) -> None:
    state, _ = arena(ROWS, TRIO, forced_rolls=[*A_B_C, 15])
    target = state.creatures["c"]
    target.conditions = [_paralysis("a", "hold")]
    events: list[Event] = []
    turn_boundary(state, target, "start", events)
    assert events == []
    assert len(target.conditions) == 1


def test_repeat_save_uses_the_imposing_dc(arena: Arena) -> None:
    state, _ = arena(ROWS, TRIO, forced_rolls=[*A_B_C, 1])
    hold = SaveEffect(
        type="save",
        ability="con",
        dc="13",
        on_failure=[
            ApplyConditionEffect(type="apply_condition", condition="paralyzed", repeat_save=RepeatSave(ability="wis"))
        ],
    )
    apply_effects(state, state.creatures["a"], state.creatures["c"], [hold], "hold", [])
    (instance,) = state.creatures["c"].conditions
    assert instance.repeat_save == ActiveRepeatSave(ability="wis", at="end", dc=13)
    assert instance.caster == "a"


def test_repeat_save_without_a_save_effect_uses_the_spell_dc(state: GameState) -> None:
    effect = ApplyConditionEffect(
        type="apply_condition", condition="paralyzed", repeat_save=RepeatSave(ability="con", boundary="start")
    )
    apply_effects(state, state.creatures["b"], state.creatures["c"], [effect], "hold", [])
    (instance,) = state.creatures["c"].conditions
    assert instance.repeat_save == ActiveRepeatSave(
        ability="con", at="start", dc=variables_for(state.creatures["b"])["spell_dc"]
    )


def test_remove_condition_effect_removes_every_instance(state: GameState) -> None:
    target = state.creatures["c"]
    target.conditions = [
        _paralysis("a", "hold_a"),
        _paralysis("b", "hold_b"),
        ActiveCondition(condition="x", source="s"),
    ]
    events: list[Event] = []
    effect = RemoveConditionEffect(type="remove_condition", conditions=["paralyzed"])
    apply_effects(state, state.creatures["a"], target, [effect], "cure", events)
    assert [c.condition for c in target.conditions] == ["x"]
    assert events == [ConditionRemoved(target="c", condition="paralyzed")]


SHATTER_ROWS = ["##########", "#........#", "##########"]
SHATTER_MEMBERS = [("a", "wren", "character", "wren", (2, 1)), ("b", "c", "monster", "wolf", (6, 1))]


@pytest.mark.parametrize("purpose", ["spell", "effect"])
def test_saving_throw_reports_its_purpose(arena: Arena, purpose: str) -> None:
    if purpose == "spell":
        state, _ = arena(SHATTER_ROWS, SHATTER_MEMBERS, forced_rolls=[20, 1, 4, 4, 4, 10])
        state, _ = apply(state, CastChoice(spell="shatter", slot=2))
        _, events = apply(state, AimChoice(at=(6, 1)))
    else:
        melee = [("a", "hero", "character", "aria", (2, 1)), ("b", "wolf", "monster", "wolf", (3, 1))]
        state, _ = arena(SHATTER_ROWS, melee, forced_rolls=[1, 20, 15, 1, 1, 10])
        _, events = apply(state, AttackChoice(attack="bite", target="hero"))
    (save,) = [event for event in events if isinstance(event, SavingThrowRolled)]
    assert save.purpose == purpose


def test_dead_bearer_skips_its_repeated_save(arena: Arena) -> None:
    state, _ = arena(ROWS, TRIO, forced_rolls=[*A_B_C, 20])
    target = state.creatures["c"]
    target.dead = True
    target.conditions = [_paralysis("a", "hold")]
    counter = state.dice.counter
    events: list[Event] = []
    turn_boundary(state, target, "end", events)
    assert (events, state.dice.counter, len(target.conditions)) == ([], counter, 1)


def test_condition_already_in_effect_through_another_is_not_announced(state: GameState) -> None:
    target = state.creatures["b"]
    target.conditions = [ActiveCondition(condition="unconscious", source="dying")]
    assert "prone" in state.conditions["unconscious"].also_apply
    events: list[Event] = []
    effect = ApplyConditionEffect(type="apply_condition", condition="prone")
    apply_effects(state, state.creatures["c"], target, [effect], "bite", events)
    assert events == []
    assert [c.condition for c in target.conditions] == ["unconscious", "prone"]
    remove = RemoveConditionEffect(type="remove_condition", conditions=["prone"])
    apply_effects(state, state.creatures["c"], target, [remove], "stand", events)
    assert events == []  # unconscious still implies prone


def test_remove_conditions_asks_keep_once_per_instance(state: GameState, mocker: MockerFixture) -> None:
    holder = state.creatures["b"]
    holder.conditions = [ActiveCondition(condition="x", source="s"), ActiveCondition(condition="y", source="s")]
    keep = mocker.Mock(side_effect=[True, False])
    remove_conditions(state, holder, keep, [])
    assert keep.call_count == 2
    assert [active.condition for active in holder.conditions] == ["x"]
