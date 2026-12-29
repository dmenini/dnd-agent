from collections.abc import Callable

import pytest

from dnd.content import ContentDB, SpellDef
from dnd.engine import apply, party_events
from dnd.engine.abilities import ability_mod
from dnd.engine.choices import CastChoice, CastOption, IllegalChoice
from dnd.engine.events import (
    AttackRolled,
    Contribution,
    DamageDealt,
    Event,
    ResourceSpent,
    SavingThrowRolled,
    SpellCast,
)
from dnd.engine.modifiers import Query, query
from dnd.engine.options import turn_options
from dnd.engine.profiles import attack_profiles
from dnd.engine.spells import cast_options, damage_expression, spell_profile
from dnd.engine.state import GameState

Arena = Callable[..., tuple[GameState, list[Event]]]

ROWS = ["############", "#..........#", "#..........#", "#..........#", "############"]
WREN = ("a", "wren", "character", "wren", (1, 2))
WOLF_FAR = ("b", "wolf", "monster", "wolf", (10, 2))
WOLF_NEAR = ("b", "near", "monster", "wolf", (2, 2))
ARIA_NEAR = ("b", "aria", "character", "aria", (2, 2))
DUMMY = ("b", "dummy", "monster", "dummy", (10, 2))
WREN_FIRST = [20, 1]
WREN_FIRST_OF_THREE = [20, 1, 1]
HIT = 15
SPELL_ATTACK_BONUS = 5
WOLF_HP = 11
WOLF_AC = 13


def _only[T](events: list[Event], kind: type[T]) -> T:
    found = [event for event in events if isinstance(event, kind)]
    assert len(found) == 1
    return found[0]


def _wren_options(state: GameState) -> list[CastOption]:
    return cast_options(state, state.creatures["wren"])


def _durable_dummy(content: ContentDB) -> dict:
    return {"dummy": content.monsters["wolf"].model_copy(update={"id": "dummy", "hp": 100})}


def test_fire_bolt_is_a_ranged_spell_attack(arena: Arena) -> None:
    state, _ = arena(ROWS, [WREN, WOLF_FAR], forced_rolls=[*WREN_FIRST, HIT, 6])
    state, events = apply(state, CastChoice(spell="fire_bolt", targets=["wolf"]))
    assert [type(event) for event in events] == [SpellCast, AttackRolled, DamageDealt]
    attack = _only(events, AttackRolled)
    damage = _only(events, DamageDealt)
    assert attack.contributions[:2] == [
        Contribution(source="proficiency", kind="add", value=2),
        Contribution(source="int_mod", kind="add", value=3),
    ]
    assert (attack.total, attack.hit) == (HIT + SPELL_ATTACK_BONUS, True)
    assert (damage.amount, damage.damage_type, damage.contributions) == (6, "fire", [])
    assert state.creatures["wolf"].hp == WOLF_HP - 6
    assert state.creatures["wren"].budget.actions == 0


def test_fire_bolt_has_disadvantage_next_to_an_enemy(arena: Arena) -> None:
    state, _ = arena(ROWS, [WREN, WOLF_FAR, WOLF_NEAR], forced_rolls=[*WREN_FIRST_OF_THREE, HIT, 3])
    _, events = apply(state, CastChoice(spell="fire_bolt", targets=["wolf"]))
    attack = _only(events, AttackRolled)
    assert (attack.d20.mode, attack.d20.rolls, attack.hit) == ("disadvantage", [HIT, 3], False)
    assert Contribution(source="hostile_adjacent", kind="disadvantage") in attack.contributions


def test_archery_does_not_boost_spells(content: ContentDB, arena: Arena) -> None:
    state, _ = arena(ROWS, [("a", "bram", "character", "bram", (1, 2)), WOLF_FAR])
    bram = state.creatures["bram"]
    fire_bolt = content.spells["fire_bolt"]
    weapon_roll = query(state, Query(kind="attack_roll", actor="bram", target="wolf", attack=attack_profiles(bram)[0]))
    spell_roll = query(
        state,
        Query(kind="attack_roll", actor="bram", target="wolf", attack=spell_profile(bram, fire_bolt, None)),
    )
    assert (weapon_roll.add, spell_roll.add) == (2, 0)


def test_shocking_grasp_advantage_against_metal_armor(arena: Arena) -> None:
    state, _ = arena(ROWS, [WREN, ARIA_NEAR], forced_rolls=[*WREN_FIRST, HIT, 3, 4])
    _, events = apply(state, CastChoice(spell="shocking_grasp", targets=["aria"]))
    attack = _only(events, AttackRolled)
    assert (attack.d20.mode, attack.d20.rolls) == ("advantage", [HIT, 3])
    assert Contribution(source="shocking_grasp", kind="advantage") in attack.contributions


def test_shocking_grasp_is_normal_against_unarmored_targets(arena: Arena) -> None:
    state, _ = arena(ROWS, [WREN, WOLF_NEAR], forced_rolls=[*WREN_FIRST, HIT, 4])
    _, events = apply(state, CastChoice(spell="shocking_grasp", targets=["near"]))
    assert _only(events, AttackRolled).d20.mode == "normal"


@pytest.mark.parametrize(("slot", "darts"), [(1, 3), (2, 4)])
def test_magic_missile_darts(arena: Arena, content: ContentDB, slot: int, darts: int) -> None:
    state, _ = arena(ROWS, [WREN, DUMMY], forced_rolls=[*WREN_FIRST, *[2] * darts], monsters=_durable_dummy(content))
    state, events = apply(state, CastChoice(spell="magic_missile", slot=slot, targets=["dummy"] * darts))
    assert [type(event) for event in events] == [SpellCast, ResourceSpent, *[DamageDealt] * darts]
    assert _only(events, SpellCast).slot == slot
    spent = _only(events, ResourceSpent)
    assert (spent.resource, spent.remaining) == (f"spell_slot_{slot}", {1: 3, 2: 1}[slot])
    darts_dealt = [event for event in events if isinstance(event, DamageDealt)]
    assert [(dart.amount, dart.damage_type) for dart in darts_dealt] == [(3, "force")] * darts
    assert state.creatures["dummy"].hp == 100 - 3 * darts
    wren = state.creatures["wren"]
    assert wren.resources[f"spell_slot_{slot}"] == {1: 3, 2: 1}[slot]
    assert wren.budget.cast_leveled_action_spell is True


@pytest.mark.parametrize(("slot", "targets"), [(1, 2), (1, 4), (2, 3)])
def test_magic_missile_needs_one_target_per_dart(arena: Arena, slot: int, targets: int) -> None:
    state, _ = arena(ROWS, [WREN, WOLF_FAR], forced_rolls=WREN_FIRST)
    with pytest.raises(IllegalChoice):
        apply(state, CastChoice(spell="magic_missile", slot=slot, targets=["wolf"] * targets))


def test_rays_after_target_drops(arena: Arena) -> None:
    # The wolf dies on ray 1, so rays 2 and 3 are skipped without rolls or error.
    state, _ = arena(ROWS, [WREN, WOLF_FAR], forced_rolls=[*WREN_FIRST, HIT, 6, 6])
    state, events = apply(state, CastChoice(spell="scorching_ray", slot=2, targets=["wolf"] * 3))
    assert len([event for event in events if isinstance(event, AttackRolled)]) == 1
    assert state.creatures["wolf"].dead


def test_cantrip_scales_with_level(content: ContentDB, arena: Arena) -> None:
    state, _ = arena(ROWS, [WREN, WOLF_FAR])
    wren = state.creatures["wren"]
    fire_bolt = next(spell for spell in wren.spells if spell.id == "fire_bolt")
    leveled = wren.model_copy(update={"level": 5})
    assert (damage_expression(wren, fire_bolt, None), damage_expression(leveled, fire_bolt, None)) == ("1d10", "2d10")
    magic_missile = next(spell for spell in wren.spells if spell.id == "magic_missile")
    assert damage_expression(wren, magic_missile, 2) == "1d4 + 1"
    burning_hands = next(spell for spell in wren.spells if spell.id == "burning_hands")
    assert damage_expression(wren, burning_hands, 3) == "3d6 + 2d6"


def test_no_slot_no_option(arena: Arena) -> None:
    state, _ = arena(ROWS, [WREN, WOLF_FAR])
    state.creatures["wren"].resources.update({"spell_slot_1": 0, "spell_slot_2": 0})
    assert {option.spell for option in _wren_options(state)} == {"fire_bolt", "ray_of_frost"}


def test_options_list_slots_targets_and_counts(arena: Arena) -> None:
    state, _ = arena(ROWS, [WREN, WOLF_FAR], forced_rolls=WREN_FIRST)
    options = {option.spell: option for option in _wren_options(state)}
    assert set(options) == {
        *("fire_bolt", "ray_of_frost", "magic_missile", "scorching_ray"),
        *("burning_hands", "thunderwave", "shatter", "misty_step", "find_familiar"),
    }
    shatter, misty_step = options["shatter"], options["misty_step"]
    assert (shatter.targets, shatter.count, shatter.shape, shatter.size_ft, shatter.range_ft) == (
        [],
        {},
        "sphere",
        10,
        60,
    )
    assert (misty_step.targets, misty_step.count, misty_step.shape, misty_step.size_ft) == ([], {}, None, None)
    assert misty_step.range_ft == 30
    assert (options["magic_missile"].slots, options["magic_missile"].count) == ([1, 2], {1: 3, 2: 4})
    assert (options["scorching_ray"].slots, options["scorching_ray"].count) == ([2], {2: 3})
    assert options["fire_bolt"].targets == ["wolf"]
    assert options["fire_bolt"].slots == []
    assert "shocking_grasp" not in options  # the wolf is out of reach
    assert any(isinstance(option, CastOption) for option in state.pending.options)  # type: ignore[union-attr]


@pytest.mark.parametrize(
    ("spell", "slot", "targets"),
    [("fire_bolt", 1, 1), ("magic_missile", None, 3), ("magic_missile", 3, 5), ("scorching_ray", 1, 3)],
)
def test_wrong_slot_is_illegal(arena: Arena, spell: str, slot: int | None, targets: int) -> None:
    state, _ = arena(ROWS, [WREN, WOLF_FAR], forced_rolls=WREN_FIRST)
    with pytest.raises(IllegalChoice):
        apply(state, CastChoice(spell=spell, slot=slot, targets=["wolf"] * targets))


@pytest.mark.parametrize(("slot", "darts"), [(1, 3), (2, 4)])
def test_darts_stop_when_a_downed_character_dies(arena: Arena, slot: int, darts: int) -> None:
    state, _ = arena(
        ROWS, [WREN, ("b", "aria", "character", "aria", (10, 2))], forced_rolls=[*WREN_FIRST, *[2] * darts]
    )
    state.creatures["aria"].hp = 0
    state, events = apply(state, CastChoice(spell="magic_missile", slot=slot, targets=["aria"] * darts))
    aria = state.creatures["aria"]
    assert len([event for event in events if isinstance(event, DamageDealt)]) == 3
    assert (aria.dead, aria.death_saves.failures) == (True, 3)


def test_bonus_action_spell_rule(arena: Arena) -> None:
    state, _ = arena(ROWS, [WREN, WOLF_FAR])
    wren = state.creatures["wren"]
    wren.budget.cast_bonus_action_spell = True
    offered = {option.spell for option in cast_options(state, wren)}
    assert "fire_bolt" in offered
    assert "magic_missile" not in offered
    assert any(isinstance(option, CastOption) for option in turn_options(state, wren))


def test_spell_cast_hidden_from_other_party(arena: Arena) -> None:
    rows = ["#######", "#.....#", "#.###.#", "#.....#", "#######"]
    state, _ = arena(rows, [("a", "wren", "character", "wren", (1, 1)), ("b", "wolf", "monster", "wolf", (4, 3))])
    hidden = SpellCast(actor="wolf", spell="fire_bolt", slot=None)
    seen = SpellCast(actor="wren", spell="fire_bolt", slot=None)
    assert party_events(state, state, "a", [hidden, seen]) == [seen]


ARIA_ALLY = ("a", "aria", "character", "aria", (2, 3))
BANDIT_NEAR = ("b", "bandit", "monster", "bandit", (3, 2))
WALLED_ROWS = ["############", "#....#.....#", "#....#.....#", "#....#.....#", "############"]
WOLF_BEHIND_WALL = ("b", "wolf", "monster", "wolf", (8, 2))
SPELL_DC = 13
SAVE_FAILED_DAMAGE = 6


def _offered(state: GameState, spell_id: str) -> CastOption | None:
    return next((option for option in _wren_options(state) if option.spell == spell_id), None)


def test_ally_spell_offers_the_party_and_the_caster(
    make_spell: Callable[..., SpellDef], wren_game: Callable[..., GameState]
) -> None:
    spell = make_spell("kindness", target={"type": "creature", "side": "ally"})
    state = wren_game([spell], [WREN, ARIA_ALLY, WOLF_NEAR], ROWS)
    option = _offered(state, "kindness")
    assert option is not None
    assert sorted(option.targets) == ["aria", "wren"]


def test_creature_types_filter_targets(
    make_spell: Callable[..., SpellDef], wren_game: Callable[..., GameState]
) -> None:
    spell = make_spell("shame", target={"type": "creature", "creature_types": ["humanoid"]})
    state = wren_game([spell], [WREN, WOLF_NEAR, BANDIT_NEAR], ROWS)
    option = _offered(state, "shame")
    assert option is not None
    assert option.targets == ["bandit"]


@pytest.mark.parametrize(
    ("targets", "legal"),
    [
        (["wren"], True),
        (["wren", "aria"], True),
        (["wren", "aria", "near"], True),
        (["wren", "wren"], False),
        (["wren", "aria", "near", "wren"], False),
        ([], False),
    ],
)
def test_distinct_targets(
    targets: list[str], legal: bool, make_spell: Callable[..., SpellDef], wren_game: Callable[..., GameState]
) -> None:
    spell = make_spell("trio", target={"type": "creatures", "count": 3, "side": "any", "repeat": False})
    state = wren_game([spell], [WREN, ARIA_ALLY, WOLF_NEAR], ROWS)
    option = _offered(state, "trio")
    assert option is not None
    assert (option.distinct, option.count) == (True, {0: 3})
    if legal:
        apply(state, CastChoice(spell="trio", targets=targets))
    else:
        with pytest.raises(IllegalChoice):
            apply(state, CastChoice(spell="trio", targets=targets))


@pytest.mark.parametrize(("roll", "damage"), [(1, SAVE_FAILED_DAMAGE), (20, 0)])
def test_single_target_save(
    roll: int, damage: int, make_spell: Callable[..., SpellDef], wren_game: Callable[..., GameState]
) -> None:
    spell = make_spell(
        "flame",
        target={"type": "creature"},
        save={"ability": "dex", "half_on_success": False},
        damage={"amount": "1d8", "damage_type": "radiant"},
    )
    state = wren_game([spell], [WREN, WOLF_NEAR], forced_rolls=[roll, SAVE_FAILED_DAMAGE])
    state, events = apply(state, CastChoice(spell="flame", targets=["near"]))
    save = _only(events, SavingThrowRolled)
    assert (save.dc, save.purpose, save.success) == (SPELL_DC, "spell", roll == 20)
    assert state.creatures["near"].hp == WOLF_HP - damage


@pytest.mark.parametrize(("roll", "damage"), [(1, 7), (20, 3)])
def test_creatures_save_halves_damage_on_success(
    roll: int, damage: int, make_spell: Callable[..., SpellDef], wren_game: Callable[..., GameState]
) -> None:
    spell = make_spell(
        "grip",
        target={"type": "creatures", "count": 1, "repeat": False},
        save={"ability": "wis"},
        damage={"amount": "1d8", "damage_type": "psychic"},
    )
    state = wren_game([spell], [WREN, WOLF_NEAR], forced_rolls=[roll, 7])
    state, _ = apply(state, CastChoice(spell="grip", targets=["near"]))
    assert state.creatures["near"].hp == WOLF_HP - damage


def test_save_spell_needs_a_known_target(
    make_spell: Callable[..., SpellDef], wren_game: Callable[..., GameState]
) -> None:
    spell = make_spell("flame", save={"ability": "dex"}, damage={"amount": "1d8", "damage_type": "radiant"})
    state = wren_game([spell], [WREN, WOLF_BEHIND_WALL], WALLED_ROWS)
    assert _offered(state, "flame") is None


def test_cast_option_carries_spell_details(arena: Arena) -> None:
    state, _ = arena(ROWS, [WREN, WOLF_FAR], forced_rolls=WREN_FIRST)
    options = {option.spell: option for option in _wren_options(state)}
    burning_hands = options["burning_hands"]
    assert burning_hands.name == "Burning Hands"
    assert burning_hands.school == "evocation"
    assert burning_hands.damage == "3d6 fire"
    assert burning_hands.description.startswith("A 15 foot cone")
    assert options["magic_missile"].damage is not None


def test_heal_spell_option_resolves_the_caster_modifier_and_names_the_side(
    make_spell: Callable[..., SpellDef], wren_game: Callable[..., GameState]
) -> None:
    spell = make_spell("mend", target={"type": "creature", "side": "ally"}, heal="1d8 + wis_mod")
    state = wren_game([spell], [WREN, ARIA_ALLY, WOLF_NEAR], ROWS)
    option = _offered(state, "mend")
    assert option is not None
    modifier = ability_mod(state.creatures["wren"].abilities["wis"])
    assert (option.heal, option.damage) == (f"1d8 + {modifier}", None)
    assert option.side == "ally"


def test_cast_option_lists_the_allowed_creature_types(
    make_spell: Callable[..., SpellDef], wren_game: Callable[..., GameState]
) -> None:
    spell = make_spell(
        "grasp",
        target={"type": "creatures", "count": 1, "side": "enemy", "repeat": False, "creature_types": ["beast"]},
        save={"ability": "wis"},
    )
    state = wren_game([spell], [WREN, WOLF_NEAR], ROWS)
    option = _offered(state, "grasp")
    assert option is not None
    assert option.creature_types == ["beast"]
