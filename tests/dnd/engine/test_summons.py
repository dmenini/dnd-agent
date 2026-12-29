import pytest

from dnd.engine.apply import apply
from dnd.engine.choices import AimChoice, CastChoice
from dnd.engine.events import UNKNOWN, Event, SpellCast, SummonAppeared
from dnd.engine.expressions import evaluate
from dnd.engine.geometry import GridMap
from dnd.engine.perception import party_events
from dnd.engine.summons import insert_after, summon_creatures, vanish
from tests.dnd.conftest import SPELL_ID, WREN_SPELL_ATTACK, WREN_WIS_MOD, Summoner
from tests.dnd.engine.conftest import Hider


def test_ids_are_owner_spell_counter(summoner: Summoner) -> None:
    state, wren, spell, effect = summoner(count=2)
    first = summon_creatures(state, wren, spell, effect, (3, 1), [])
    second = summon_creatures(state, wren, spell, effect, (3, 1), [])
    assert [creature.id for creature in first + second] == [f"wren.{SPELL_ID}.{number}" for number in (1, 2, 3, 4)]
    assert state.summon_counter == 4


def test_own_turn_summon_inserted_after_owner(summoner: Summoner) -> None:
    state, wren, spell, effect = summoner(count=2)
    state.turn_order = ["wolf", "wren", "other"]
    state.turn_index = 1
    summon_creatures(state, wren, spell, effect, (3, 1), [])
    assert state.turn_order == ["wolf", "wren", f"wren.{SPELL_ID}.1", f"wren.{SPELL_ID}.2", "other"]
    assert state.turn_index == 1


def test_insert_keeps_current_actor_when_owner_is_last(summoner: Summoner) -> None:
    state, wren, spell, effect = summoner()
    state.turn_order = ["wolf", "wren"]
    state.turn_index = 1
    summon_creatures(state, wren, spell, effect, (3, 1), [])
    assert state.turn_order[state.turn_index] == "wren"
    assert state.turn_order[-1] == f"wren.{SPELL_ID}.1"


def test_insert_before_current_index_shifts_it(summoner: Summoner) -> None:
    state, _, _, _ = summoner()
    state.turn_order = ["wren", "wolf"]
    state.turn_index = 1
    insert_after(state, "wren", "extra")
    assert (state.turn_order, state.turn_index) == (["wren", "extra", "wolf"], 2)


def test_commanded_summon_has_no_initiative_slot(summoner: Summoner) -> None:
    state, wren, spell, effect = summoner(control="commanded")
    order = list(state.turn_order)
    created = summon_creatures(state, wren, spell, effect, (3, 1), [])
    assert state.turn_order == order
    assert created[0].id in state.creatures


def test_extra_summons_use_nearest_free_cells_in_fixed_order(summoner: Summoner) -> None:
    state, wren, spell, effect = summoner(count=3)
    state.creatures["wolf"].position = (2, 2)  # a creature stands next to the aim
    created = summon_creatures(state, wren, spell, effect, (3, 2), [])
    assert [creature.position for creature in created] == [(3, 2), (2, 1), (3, 1)]


def test_attack_expressions_use_caster_variables(summoner: Summoner) -> None:
    state, wren, spell, effect = summoner(attack_bonus="spell_attack", damage="1d8 + wis_mod")
    created = summon_creatures(state, wren, spell, effect, (3, 1), [])
    assert [(attack.to_hit, attack.damage) for attack in created[0].attacks] == [
        (WREN_SPELL_ATTACK, f"1d8 + {WREN_WIS_MOD}")
    ]
    assert state.summon_defs["wolf"].attacks[0].to_hit != WREN_SPELL_ATTACK  # the shared def is untouched


def test_marker_condition_carries_concentration_and_end(summoner: Summoner) -> None:
    state, wren, spell, effect = summoner()
    created = summon_creatures(state, wren, spell, effect, (3, 1), [])
    marker = created[0].conditions[0]
    assert (marker.condition, marker.caster, marker.source, marker.concentration) == (
        "summoned",
        "wren",
        SPELL_ID,
        True,
    )
    assert marker.end is not None
    assert (marker.end.of, marker.end.round) == ("wren", state.round + 10)
    summon = created[0].summon
    assert summon is not None
    assert (summon.owner, summon.control) == ("wren", "own_turn")
    assert created[0].party == wren.party


def test_names_numbered_across_living_creatures(summoner: Summoner) -> None:
    state, wren, spell, effect = summoner(count=2)
    single = summon_creatures(state, wren, spell, summoner()[3], (3, 1), [])
    assert single[0].name == "Wolf 2"  # a plain Wolf already fights on the other side
    vanish(state, state.creatures[single[0].id], "killed", [])
    again = summon_creatures(state, wren, spell, effect, (3, 2), [])
    assert [creature.name for creature in again] == ["Wolf 2", "Wolf 3"]


def test_cast_then_aim_creates_summons_and_reports_them(summoner: Summoner) -> None:
    state, _, _, _ = summoner(target="cell", count=2)
    state, _ = apply(state, CastChoice(spell=SPELL_ID, slot=1))
    assert state.pending is not None
    assert state.pending.kind == "aim"
    state, events = apply(state, AimChoice(at=(3, 1)))
    appeared = [event for event in events if isinstance(event, SummonAppeared)]
    assert [(event.owner, event.summon, event.cell) for event in appeared] == [
        ("wren", f"wren.{SPELL_ID}.1", (3, 1)),
        ("wren", f"wren.{SPELL_ID}.2", (2, 1)),
    ]
    assert state.creatures[f"wren.{SPELL_ID}.1"].position == (3, 1)
    assert state.creatures["wren"].concentration is not None
    assert any(isinstance(event, SpellCast) for event in events)


def test_self_target_summons_next_to_caster(summoner: Summoner) -> None:
    state, _, _, _ = summoner(target="self")
    state, events = apply(state, CastChoice(spell=SPELL_ID, slot=1))
    appeared = [event for event in events if isinstance(event, SummonAppeared)]
    assert [event.cell for event in appeared] == [(2, 1)]
    assert state.creatures["wren"].concentration is not None


def test_foes_hear_of_a_summon_only_where_they_see(summoner: Summoner) -> None:
    before, _, _, _ = summoner(target="self")
    after, events = apply(before, CastChoice(spell=SPELL_ID, slot=1))
    owner_view: list[Event] = party_events(before, after, "heroes", events)
    assert any(isinstance(event, SummonAppeared) for event in owner_view)
    walled = GridMap.from_rows(["#######", "#..#..#", "#..#..#", "#..#..#", "#######"])  # a wall hides the cell
    before.grid, after.grid = walled, walled
    foe_view = party_events(before, after, "foes", events)
    assert not any(isinstance(event, SummonAppeared) for event in foe_view)


LOW_WISDOM = 8  # Wisdom modifier -1
DIE = 5


@pytest.mark.parametrize(
    ("damage", "text", "total"),
    [
        ("1d8 + wis_mod", "1d8 - 1", DIE - 1),
        ("1d8 - wis_mod", "1d8 + 1", DIE + 1),
        ("1d8 + wis_mod // 2", "1d8 + -1 // 2", DIE - 1),
        ("max(1, 1d8 + wis_mod)", "max(1, 1d8 - 1)", DIE - 1),
    ],
)
def test_negative_modifier_gives_a_sane_damage_expression(
    summoner: Summoner, damage: str, text: str, total: int
) -> None:
    state, wren, spell, effect = summoner(damage=damage)
    wren.abilities["wis"] = LOW_WISDOM
    created = summon_creatures(state, wren, spell, effect, (3, 1), [])
    filled = created[0].attacks[0].damage
    assert filled == text
    state.dice.forced = [DIE]
    assert evaluate(filled, {}, state.dice).total == total


def test_extra_summons_stay_on_the_aimed_side_of_a_wall(summoner: Summoner) -> None:
    state, wren, spell, effect = summoner(count=6)
    state.grid = GridMap.from_rows(["#########", "#...#...#", "#...#...#", "#########"])
    state.creatures["wolf"].position = (7, 2)
    created = summon_creatures(state, wren, spell, effect, (3, 1), [])
    assert [creature.position for creature in created] == [(3, 1), (2, 1), (2, 2), (3, 2), (1, 2)]


def test_foes_who_see_the_summon_learn_its_name_but_not_a_hidden_owner(summoner: Summoner, hidden: Hider) -> None:
    before, _, _, _ = summoner(target="self")
    after, events = apply(before, CastChoice(spell=SPELL_ID, slot=1))
    for state in (before, after):  # the owner stays hidden from the foes
        hidden(state, "wren", 100)
    seen = [event for event in party_events(before, after, "foes", events) if isinstance(event, SummonAppeared)]
    summon = after.creatures[f"wren.{SPELL_ID}.1"]
    assert [(event.owner, event.summon, event.name) for event in seen] == [(UNKNOWN, summon.id, summon.name)]
