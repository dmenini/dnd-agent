from collections.abc import Callable
from typing import Literal

import pytest

from dnd.content import SpellDef, SummonEffect
from dnd.engine.apply import apply
from dnd.engine.choices import AimChoice, CastChoice
from dnd.engine.events import Event, SpellCast, SummonAppeared
from dnd.engine.geometry import GridMap
from dnd.engine.perception import party_events
from dnd.engine.state import Creature, GameState
from dnd.engine.summons import insert_after, summon_creatures

ROWS = ["#######", "#.....#", "#.....#", "#.....#", "#######"]
MEMBERS = [("heroes", "wren", "character", "wren", (1, 1)), ("foes", "wolf", "monster", "wolf", (5, 3))]
SPELL_ID = "call_pack"
WREN_SPELL_ATTACK = 5
WREN_WIS_MOD = 1

Control = Literal["own_turn", "commanded"]
Summoner = Callable[..., tuple[GameState, Creature, SpellDef, SummonEffect]]


@pytest.fixture
def summoner(make_spell: Callable[..., SpellDef], wren_game: Callable[..., GameState]) -> Summoner:
    """A game where Wren knows a summon spell. Returns the state, Wren, the spell and its summon effect."""

    def build(
        control: Control = "own_turn", count: int = 1, target: str = "self", **summon_fields: object
    ) -> tuple[GameState, Creature, SpellDef, SummonEffect]:
        summon = {
            "type": "summon",
            "monster": "wolf",
            "control": control,
            "count": count,
            "until": {"type": "rounds", "rounds": 10},
            **summon_fields,
        }
        spell = make_spell(
            SPELL_ID, level=1, concentration=True, range_ft=30, target={"type": target}, effects=[summon]
        )
        state = wren_game([spell], MEMBERS, rows=ROWS)
        effect = spell.effects[0]
        assert isinstance(effect, SummonEffect)
        return state, state.creatures["wren"], spell, effect

    return build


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


def test_can_attack_false_leaves_no_attacks(summoner: Summoner) -> None:
    state, wren, spell, effect = summoner(can_attack=False)
    created = summon_creatures(state, wren, spell, effect, (3, 1), [])
    assert created[0].attacks == []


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
    assert (summon.owner, summon.spell, summon.control) == ("wren", SPELL_ID, "own_turn")
    assert created[0].party == wren.party


def test_names_numbered_across_living_creatures(summoner: Summoner) -> None:
    state, wren, spell, effect = summoner(count=2)
    single = summon_creatures(state, wren, spell, summoner()[3], (3, 1), [])
    assert single[0].name == "Wolf 2"  # a plain Wolf already fights on the other side
    state.creatures[single[0].id].hp = 0
    state.creatures[single[0].id].gone = True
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
