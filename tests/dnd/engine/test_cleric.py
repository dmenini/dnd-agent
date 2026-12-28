from collections.abc import Callable

import pytest

from dnd.content import ContentDB, SpellDef
from dnd.engine import apply, new_game
from dnd.engine.abilities import variables_for
from dnd.engine.choices import AttackChoice, CastChoice, IllegalChoice, SimpleChoice, UseChoice
from dnd.engine.combat import apply_damage, take_damage
from dnd.engine.events import ConcentrationEnded, DamageDealt, Event, Healed, SavingThrowRolled
from dnd.engine.modifiers import Query, query
from dnd.engine.options import turn_options
from dnd.engine.predicates import condition_ids
from dnd.engine.profiles import attack_profiles
from dnd.engine.spells import _effect_kind, cast_options
from dnd.engine.state import GameState
from dnd.engine.stats import armor_class

Arena = Callable[..., tuple[GameState, list[Event]]]

ROWS = ["############", "#..........#", "#..........#", "#..........#", "############"]
IONE = ("a", "ione", "character", "ione", (1, 2))
ARIA = ("a", "aria", "character", "aria", (2, 2))
GHOUL = ("b", "ghoul", "monster", "ghoul", (3, 2))
CUTTHROAT = ("b", "cutthroat", "monster", "cutthroat", (3, 2))
BANDIT_ONE = ("b", "bandit_1", "monster", "bandit", (5, 1))
BANDIT_TWO = ("b", "bandit_2", "monster", "bandit", (5, 3))
IONE_FIRST = [20, 1, 1]
ENEMY_FIRST = [10, 1, 20]
FAIL = 1
PASS = 20
HIT = 15
SURE_HIT = 19  # beats the AC 19 of aria, not a critical hit
SPELL_DC = 13
SPELL_ATTACK = 5
BLESS_DIE = 4


def _ione_turn_options(state: GameState) -> None:
    """Refresh the pending options after a test changed the state by hand."""
    assert state.pending is not None
    ione = state.creatures[state.pending.actor]
    state.pending = state.pending.model_copy(update={"options": turn_options(state, ione)})


def test_ione_sheet(content: ContentDB) -> None:
    state, _ = new_game(content, "grave_robbers", 1)
    ione = state.creatures["ione"]
    assert ione.max_hp == 24
    assert armor_class(state, ione)[0] == 16
    assert (ione.resources["spell_slot_1"], ione.resources["spell_slot_2"]) == (4, 2)
    assert ione.resources["channel_divinity"] == 1
    variables = variables_for(ione, spell_level=1)
    assert (variables["spell_dc"], variables["spell_attack"]) == (SPELL_DC, SPELL_ATTACK)
    assert [spell.id for spell in ione.spells][:2] == ["sacred_flame", "bless"]


def test_bless_adds_a_d4_to_attacks_and_saves(arena: Arena) -> None:
    state, _ = arena(ROWS, [IONE, ARIA, GHOUL], forced_rolls=IONE_FIRST)
    state, _ = apply(state, CastChoice(spell="bless", slot=1, targets=["ione", "aria"]))
    assert state.creatures["ione"].concentration is not None
    aria = state.creatures["aria"]
    attack = query(state, Query(kind="attack_roll", actor="aria", target="ghoul", attack=attack_profiles(aria)[0]))
    save = query(state, Query(kind="saving_throw", actor="aria", ability="con"))
    ghoul_attack = query(
        state,
        Query(kind="attack_roll", actor="ghoul", target="aria", attack=attack_profiles(state.creatures["ghoul"])[0]),
    )
    for result in (attack, save):
        (blessing,) = [c for c in result.contributions if c.kind == "add"]
        assert blessing.source == "blessed"
        assert len(blessing.dice) == 1
        assert 1 <= blessing.dice[0] <= BLESS_DIE
        assert blessing.value == blessing.dice[0]
    assert not any(c.kind == "add" for c in ghoul_attack.contributions)


def test_shield_of_faith_raises_ac_until_concentration_ends(arena: Arena) -> None:
    state, _ = arena(ROWS, [IONE, ARIA, GHOUL], forced_rolls=[*IONE_FIRST, FAIL])
    aria_ac = armor_class(state, state.creatures["aria"])[0]
    state, _ = apply(state, CastChoice(spell="shield_of_faith", slot=1, targets=["aria"]))
    assert armor_class(state, state.creatures["aria"])[0] == aria_ac + 2
    events: list[Event] = []
    take_damage(state, state.creatures["ione"], 5, False, events)
    assert ConcentrationEnded(actor="ione", spell="shield_of_faith", reason="damage") in events
    assert armor_class(state, state.creatures["aria"])[0] == aria_ac


def test_hold_person_skips_a_ghoul_and_paralyzes_a_bandit(arena: Arena) -> None:
    members = [IONE, ARIA, GHOUL, BANDIT_ONE]
    state, _ = arena(ROWS, members, forced_rolls=[20, 1, 1, 1, FAIL])
    (option,) = [o for o in cast_options(state, state.creatures["ione"]) if o.spell == "hold_person"]
    assert option.targets == ["bandit_1"]
    with pytest.raises(IllegalChoice):
        apply(state, CastChoice(spell="hold_person", slot=2, targets=["ghoul"]))
    state, events = apply(state, CastChoice(spell="hold_person", slot=2, targets=["bandit_1"]))
    (save,) = [e for e in events if isinstance(e, SavingThrowRolled)]
    assert (save.actor, save.dc, save.success) == ("bandit_1", SPELL_DC, False)
    assert "paralyzed" in condition_ids(state, state.creatures["bandit_1"])
    assert state.creatures["ione"].concentration is not None


def test_ghoul_claws_paralyze_and_lesser_restoration_cures(arena: Arena) -> None:
    state, _ = arena(ROWS, [IONE, ARIA, GHOUL], forced_rolls=[10, 1, 20, HIT, 3, 3, FAIL])
    assert state.pending is not None
    assert state.pending.actor == "ghoul"
    state, events = apply(state, AttackChoice(attack="claws", target="aria"))
    (save,) = [e for e in events if isinstance(e, SavingThrowRolled)]
    assert (save.actor, save.ability, save.dc, save.success) == ("aria", "con", 10, False)
    assert "paralyzed" in condition_ids(state, state.creatures["aria"])
    state, _ = apply(state, SimpleChoice(type="end_turn"))
    assert state.pending is not None
    assert state.pending.actor == "ione"
    state, _ = apply(state, CastChoice(spell="lesser_restoration", slot=2, targets=["aria"], condition="paralyzed"))
    assert "paralyzed" not in condition_ids(state, state.creatures["aria"])


def test_ghoul_takes_no_poison_damage(arena: Arena) -> None:
    state, _ = arena(ROWS, [IONE, ARIA, GHOUL], forced_rolls=IONE_FIRST)
    ghoul = state.creatures["ghoul"]
    events: list[Event] = []
    apply_damage(state, state.creatures["ione"], ghoul, 9, [9], "poison", events)
    assert ghoul.hp == ghoul.max_hp
    (dealt,) = [e for e in events if isinstance(e, DamageDealt)]
    assert (dealt.amount, dealt.adjustment) == (0, "immune")


def test_cutthroat_poisons(arena: Arena) -> None:
    state, _ = arena(ROWS, [IONE, ARIA, CUTTHROAT], forced_rolls=[10, 1, 20, SURE_HIT, 3, FAIL])
    state, events = apply(state, AttackChoice(attack="scimitar", target="aria"))
    (save,) = [e for e in events if isinstance(e, SavingThrowRolled)]
    assert (save.ability, save.dc, save.success) == ("con", 11, False)
    assert "poisoned" in condition_ids(state, state.creatures["aria"])
    (profile, *_) = attack_profiles(state.creatures["aria"])
    result = query(state, Query(kind="attack_roll", actor="aria", target="cutthroat", attack=profile))
    assert any(c.kind == "disadvantage" for c in result.contributions)


def test_preserve_life_heals_the_party(arena: Arena) -> None:
    state, _ = arena(ROWS, [IONE, ARIA, GHOUL], forced_rolls=IONE_FIRST)
    state.creatures["aria"].hp = 1
    state.creatures["aria"].max_hp = 40
    _ione_turn_options(state)
    state, events = apply(state, UseChoice(action="preserve_life", target="ione"))
    healed = {e.target: e.amount for e in events if isinstance(e, Healed)}
    assert healed == {"aria": 15}
    assert state.creatures["aria"].hp == 16
    assert state.creatures["ione"].resources["channel_divinity"] == 0


@pytest.mark.parametrize(("follow_up", "offered"), [("sacred_flame", True), ("guiding_bolt", False)])
def test_healing_word_is_a_bonus_action(arena: Arena, follow_up: str, offered: bool) -> None:
    state, _ = arena(ROWS, [IONE, ARIA, BANDIT_ONE], forced_rolls=[*IONE_FIRST, 3])
    state.creatures["aria"].hp = 1
    state, events = apply(state, CastChoice(spell="healing_word", slot=1, targets=["aria"]))
    assert any(isinstance(e, Healed) for e in events)
    spells = {o.spell for o in cast_options(state, state.creatures["ione"])}
    assert (follow_up in spells) is offered


def test_grave_robbers_loads(content: ContentDB) -> None:
    state, _ = new_game(content, "grave_robbers", 1)
    assert sorted(state.creatures) == ["aria", "bandit_1", "cutthroat_1", "ghoul_1", "ghoul_2", "ione", "wren"]
    assert state.creatures["ghoul_1"].position != state.creatures["ghoul_2"].position


def test_hold_person_at_slot_two_takes_one_target(arena: Arena) -> None:
    state, _ = arena(ROWS, [IONE, ARIA, BANDIT_ONE, BANDIT_TWO], forced_rolls=[20, 1, 1, 1])
    with pytest.raises(IllegalChoice):
        apply(state, CastChoice(spell="hold_person", slot=2, targets=["bandit_1", "bandit_2"]))


def test_each_target_of_a_save_spell_rolls_its_own_save(arena_content: Callable[..., ContentDB]) -> None:
    content = arena_content(ROWS, [IONE, ARIA, BANDIT_ONE, BANDIT_TWO])
    hold_two = SpellDef.model_validate(
        {
            **content.spells["hold_person"].model_dump(mode="json"),
            "id": "hold_two",
            "target": {"type": "creatures", "count": 2, "side": "enemy", "repeat": False},
        }
    )
    ione = content.characters["ione"].model_copy(update={"spells": ["hold_two"]})
    extended = content.extend(spells={"hold_two": hold_two}, characters={"ione": ione})
    state, _ = new_game(extended, "arena", 1, forced_rolls=[20, 1, 1, 1, FAIL, PASS])
    state, events = apply(state, CastChoice(spell="hold_two", slot=2, targets=["bandit_2", "bandit_1"]))
    saves = [e for e in events if isinstance(e, SavingThrowRolled)]
    assert [(e.actor, e.success) for e in saves] == [("bandit_2", False), ("bandit_1", True)]
    assert "paralyzed" in condition_ids(state, state.creatures["bandit_2"])
    assert "paralyzed" not in condition_ids(state, state.creatures["bandit_1"])


@pytest.mark.parametrize(
    ("spell_id", "effect"),
    [
        ("bless", "buff"),
        ("shield_of_faith", "buff"),
        ("lesser_restoration", "cure"),
        ("hold_person", "control"),
        ("sacred_flame", "damage"),
        ("guiding_bolt", "damage"),
        ("healing_word", "heal"),
        ("cure_wounds", "heal"),
    ],
)
def test_effect_kind_of_the_cleric_spells(content: ContentDB, spell_id: str, effect: str) -> None:
    assert _effect_kind(content.spells[spell_id]) == effect
