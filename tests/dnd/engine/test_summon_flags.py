from collections.abc import Callable

import pytest

from dnd.content import SpellDef
from dnd.engine.apply import apply
from dnd.engine.choices import AimChoice, CastChoice
from dnd.engine.events import DamageDealt, Event
from dnd.engine.movement import occupied_cells, provokers_by_cell
from dnd.engine.options import attack_options
from dnd.engine.spells import _targets_of, resolve_aim
from dnd.engine.state import Creature, GameState
from dnd.engine.summons import vanish
from dnd.engine.turns import check_encounter_end
from dnd.engine.view import party_view
from dnd.engine.visibility import knows, sees
from tests.dnd.engine.conftest import SPELL_ID, Summoner

SUMMON = f"wren.{SPELL_ID}.1"
HOSTILE_FLAGS = {"targetable": False, "sees": False, "blocks": False}


def _set_flag(summon: Creature, flag: str, value: bool) -> None:
    assert summon.summon is not None
    summon.summon = summon.summon.model_copy(update={flag: value})


def _summoned(summoner: Summoner, **flags: bool) -> tuple[GameState, Creature]:
    """Wren has cast the summon spell. The summon carries `flags` (others stay as the spell gave them)."""
    state, _, _, _ = summoner()
    state, _ = apply(state, CastChoice(spell=SPELL_ID, slot=1))
    summon = state.creatures[SUMMON]
    for flag, value in flags.items():
        _set_flag(summon, flag, value)
    return state, summon


def test_party_alive_only_through_summon_loses(summoner: Summoner) -> None:
    state, _ = _summoned(summoner)
    state.creatures["wren"].hp = 0
    assert state.creatures[SUMMON].is_conscious
    events: list[Event] = []
    assert check_encounter_end(state, events)
    assert state.outcome is not None
    assert state.outcome.winner == "foes"


def test_untargetable_summon_not_in_attack_options(summoner: Summoner) -> None:
    state, summon = _summoned(summoner, targetable=False)
    wolf = state.creatures["wolf"]
    wolf.position = (summon.position[0] + 1, summon.position[1])
    wolf.budget.actions = 1
    targets = {target for option in attack_options(state, wolf) for target in option.targets}
    assert SUMMON not in targets
    _set_flag(summon, "targetable", True)
    targets = {target for option in attack_options(state, wolf) for target in option.targets}
    assert SUMMON in targets


def test_summon_without_sees_adds_no_vision(summoner: Summoner) -> None:
    state, summon = _summoned(summoner, sees=False)
    state.creatures["wren"].hp = 0
    assert not any(sees(state, "heroes", cell) for cell in [summon.position, (3, 2), (5, 3)])
    _set_flag(summon, "sees", True)
    assert sees(state, "heroes", (3, 2))


def test_non_blocking_summon_leaves_cell_free(summoner: Summoner) -> None:
    state, summon = _summoned(summoner, blocks=False)
    assert summon.position not in occupied_cells(state, "wolf")
    _set_flag(summon, "blocks", True)
    assert summon.position in occupied_cells(state, "wolf")


def test_no_opportunity_attack_against_untargetable_summon(summoner: Summoner) -> None:
    state, summon = _summoned(summoner, targetable=False)
    wolf = state.creatures["wolf"]
    wolf.position = (summon.position[0] + 1, summon.position[1])
    summon.budget.movement_left_ft = 30
    away = [(summon.position[0] - 1, summon.position[1])]
    assert provokers_by_cell(state, summon, away) == {}
    _set_flag(summon, "targetable", True)
    assert provokers_by_cell(state, summon, away) == {away[0]: ["wolf"]}


def test_gone_summon_hidden_from_party_view_and_targets(summoner: Summoner) -> None:
    state, summon = _summoned(summoner)
    assert SUMMON in {creature.id for creature in party_view(state, "heroes").creatures}
    vanish(state, summon, "expired", [])
    for debug in (False, True):
        view = party_view(state, "heroes", debug=debug)
        assert SUMMON not in {creature.id for creature in view.creatures}
        assert SUMMON not in view.turn_order
    assert not knows(state, "heroes", summon)
    assert not knows(state, "foes", summon)
    assert summon.position not in occupied_cells(state, "wolf")
    assert SUMMON in state.creatures
    assert SUMMON in state.turn_order


def _area_damage(state: GameState, spell: SpellDef) -> set[str]:
    events: list[Event] = []
    state.dice.forced = [3]
    resolve_aim(state, state.creatures["wren"], spell, None, AimChoice(at=(3, 2)), events)
    return {event.target for event in events if isinstance(event, DamageDealt)}


def test_area_spell_skips_untargetable_summon(summoner: Summoner, make_spell: Callable[..., SpellDef]) -> None:
    state, summon = _summoned(summoner, targetable=False)
    summon.position = (3, 2)
    state.creatures["wolf"].position = (3, 3)
    spell = make_spell(
        "test_effect",
        target={"type": "area", "shape": "sphere", "size_ft": 5, "origin": "point"},
        damage={"amount": "1d6", "damage_type": "fire"},
    )
    assert SUMMON not in _area_damage(state, spell)
    _set_flag(summon, "targetable", True)
    assert SUMMON in _area_damage(state, spell)


@pytest.mark.parametrize(("targetable", "listed"), [(True, True), (False, False)])
def test_heal_spell_can_target_targetable_summon(
    summoner: Summoner, make_spell: Callable[..., SpellDef], targetable: bool, listed: bool
) -> None:
    state, _ = _summoned(summoner, targetable=targetable)
    spell = make_spell("test_effect", target={"type": "creature", "side": "ally"}, range_ft=60)
    assert (SUMMON in _targets_of(state, state.creatures["wren"], spell)) is listed
