from collections.abc import Callable

import pytest
from pydantic import ValidationError

from dnd.content import SpellDef
from dnd.content.schema.effects import SplitHealEffect
from dnd.content.schema.predicates import SpellMinLevel
from dnd.content.schema.rules import Rule
from dnd.engine import apply
from dnd.engine.choices import CastChoice
from dnd.engine.combat import apply_effects, take_damage
from dnd.engine.events import Event, Healed
from dnd.engine.predicates import condition_ids
from dnd.engine.state import GameState, SourcedRule

ROWS = ["############", "#..........#", "#..........#", "#..........#", "############"]
WREN = ("a", "wren", "character", "wren", (1, 2))
ARIA = ("a", "aria", "character", "aria", (2, 3))
ARIA_FAR = ("a", "aria", "character", "aria", (8, 3))
BRAM = ("a", "bram", "character", "bram", (3, 2))
WOLF_FAR = ("b", "wolf", "monster", "wolf", (10, 2))
WIS_MOD = 1


HEAL_FIELDS = {
    "name": "Mend",
    "description": "A test healing spell.",
    "level": 1,
    "school": "abjuration",
    "target": {"type": "creature", "side": "ally"},
    "heal": "1d8 + wis_mod",
    "upcast": {"heal": "1d8"},
}


@pytest.fixture
def heal_spell(make_spell: Callable[..., SpellDef]) -> Callable[..., SpellDef]:
    def build(**changes: object) -> SpellDef:
        return make_spell("mend", **{**HEAL_FIELDS, **changes})

    return build


@pytest.fixture
def cleric_game(wren_game: Callable[..., GameState]) -> Callable[..., GameState]:
    """Wren knows `spell`. Members default to Wren, Aria and a far wolf."""

    def build(spell: SpellDef, forced_rolls: list[int], members: list[tuple] | None = None) -> GameState:
        return wren_game([spell], members or [WREN, ARIA, WOLF_FAR], ROWS, forced_rolls)

    return build


def _healed(events: list[Event]) -> dict[str, int]:
    return {event.target: event.amount for event in events if isinstance(event, Healed)}


@pytest.mark.parametrize(("slot", "rolls"), [(1, [5]), (2, [5, 3])])
def test_heal_spell_upcasts(
    slot: int, rolls: list[int], heal_spell: Callable[..., SpellDef], cleric_game: Callable[..., GameState]
) -> None:
    state = cleric_game(heal_spell(), rolls)
    state.creatures["aria"].hp = 1
    state, events = apply(state, CastChoice(spell="mend", slot=slot, targets=["aria"]))
    assert _healed(events) == {"aria": sum(rolls) + WIS_MOD}
    assert state.creatures["aria"].hp == 1 + sum(rolls) + WIS_MOD


@pytest.mark.parametrize(
    ("spell_changes", "slot", "rolls", "bonus"),
    [({}, 2, [4, 4], 4), ({"level": 0, "upcast": None}, None, [4], 0)],
    ids=["slot_two", "cantrip_heal"],
)
def test_disciple_of_life_adds_two_plus_slot(
    spell_changes: dict[str, object],
    slot: int | None,
    rolls: list[int],
    bonus: int,
    heal_spell: Callable[..., SpellDef],
    cleric_game: Callable[..., GameState],
) -> None:
    state = cleric_game(heal_spell(**spell_changes), rolls)
    disciple = Rule(affects="healing", add="2 + spell_level", when=SpellMinLevel(type="spell_min_level", level=1))
    state.creatures["wren"].rules.append(SourcedRule(source="disciple_of_life", rule=disciple))
    state.creatures["aria"].hp = 1
    _, events = apply(state, CastChoice(spell="mend", slot=slot, targets=["aria"]))
    assert _healed(events) == {"aria": sum(rolls) + WIS_MOD + bonus}


def test_heal_brings_a_dying_ally_up(
    heal_spell: Callable[..., SpellDef], cleric_game: Callable[..., GameState]
) -> None:
    state = cleric_game(heal_spell(), [5])
    aria = state.creatures["aria"]
    take_damage(state, aria, aria.hp, False, [])
    assert "unconscious" in condition_ids(state, aria)
    state, _ = apply(state, CastChoice(spell="mend", slot=1, targets=["aria"]))
    aria = state.creatures["aria"]
    assert aria.hp == 5 + WIS_MOD
    assert "unconscious" not in condition_ids(state, aria)


def test_split_heal_caps_at_half_and_prefers_the_most_hurt(
    heal_spell: Callable[..., SpellDef], cleric_game: Callable[..., GameState]
) -> None:
    state = cleric_game(heal_spell(), [], members=[WREN, ARIA, BRAM, WOLF_FAR])
    for creature_id, hp in {"wren": 20, "aria": 2, "bram": 10}.items():
        state.creatures[creature_id].max_hp = 24
        state.creatures[creature_id].hp = hp
    effect = SplitHealEffect(type="split_heal", amount=15, range_ft=30)
    events: list[Event] = []
    apply_effects(state, state.creatures["wren"], state.creatures["wren"], [effect], "preserve_life", events)
    assert _healed(events) == {"aria": 10, "bram": 2}
    assert [state.creatures[c].hp for c in ("wren", "aria", "bram")] == [20, 12, 12]


def test_split_heal_skips_allies_out_of_range(
    heal_spell: Callable[..., SpellDef], cleric_game: Callable[..., GameState]
) -> None:
    state = cleric_game(heal_spell(), [], members=[WREN, ARIA_FAR, WOLF_FAR])
    state.creatures["aria"].hp = 1
    effect = SplitHealEffect(type="split_heal", amount=15, range_ft=5)
    events: list[Event] = []
    apply_effects(state, state.creatures["wren"], state.creatures["wren"], [effect], "preserve_life", events)
    assert _healed(events) == {}


@pytest.mark.parametrize(
    "changes",
    [
        {"target": {"type": "creature"}},
        {"target": {"type": "self"}},
        {"attack": "ranged"},
        {"save": {"ability": "wis"}},
    ],
    ids=["enemy_target", "self_target", "attack", "save"],
)
def test_heal_needs_an_ally_target_and_no_attack_or_save(
    changes: dict[str, object], heal_spell: Callable[..., SpellDef]
) -> None:
    with pytest.raises(ValidationError):
        heal_spell(**changes)
