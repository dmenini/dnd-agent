from collections.abc import Callable, Sequence

import pytest
from pydantic import ValidationError

from dnd.content import ConditionDef, RemoveConditionEffect, SpellDef
from dnd.engine import apply, party_events
from dnd.engine.choices import CastChoice, SimpleChoice
from dnd.engine.combat import apply_effects, take_damage
from dnd.engine.durations import add_condition, turn_boundary
from dnd.engine.events import ConcentrationEnded, ConcentrationReason, Event, SavingThrowRolled
from dnd.engine.state import ActiveCondition, Concentration, GameState

Member = tuple[str, str, str, str, tuple[int, int]]
ROWS = ["############", "#..........#", "#..........#", "#..........#", "############"]
WREN = ("a", "wren", "character", "wren", (1, 2))
ARIA = ("a", "aria", "character", "aria", (2, 3))
BRAM = ("a", "bram", "character", "bram", (3, 2))
WOLF = ("b", "wolf", "monster", "wolf", (6, 2))
MEMBERS = [WREN, ARIA, BRAM, WOLF]
TEST_CONDITIONS = ["blessed", "warded", "hexed"]
FAIL = 1
PASS = 20
BLESSED = {"type": "apply_condition", "condition": "blessed", "until": {"type": "rounds", "rounds": 10}}


BLESS_FIELDS = {
    "description": "A test concentration spell.",
    "level": 1,
    "school": "enchantment",
    "target": {"type": "creatures", "count": 2, "side": "ally", "repeat": False},
    "concentration": True,
    "effects": [BLESSED],
}


@pytest.fixture
def bless_spell(make_spell: Callable[..., SpellDef]) -> Callable[..., SpellDef]:
    def build(spell_id: str = "bless_test", **changes: object) -> SpellDef:
        return make_spell(spell_id, **{**BLESS_FIELDS, **changes})

    return build


@pytest.fixture
def concentration_game(wren_game: Callable[..., GameState]) -> Callable[..., GameState]:
    """Wren with 60 HP and the test conditions. Members default to MEMBERS, rows to ROWS."""
    conditions = {cid: ConditionDef(id=cid, name=cid, description="A test condition.") for cid in TEST_CONDITIONS}
    conditions["paralyzed"] = ConditionDef(id="paralyzed", name="Paralyzed", description="Test.", incapacitated=True)

    def build(
        spells: list[SpellDef],
        forced_rolls: Sequence[int] = (),
        members: list[Member] | None = None,
        rows: list[str] | None = None,
    ) -> GameState:
        state = wren_game(spells, members or MEMBERS, rows or ROWS, forced_rolls, conditions)
        state.creatures["wren"].hp = state.creatures["wren"].max_hp = 60
        return state

    return build


def _blessed(state: GameState) -> list[str]:
    return [
        cid for cid, creature in state.creatures.items() if any(c.condition == "blessed" for c in creature.conditions)
    ]


def _endings(events: list[Event]) -> list[ConcentrationEnded]:
    return [event for event in events if isinstance(event, ConcentrationEnded)]


def _link(state: GameState, caster: str, targets: list[str]) -> None:
    """Give `caster` a concentration record and one linked instance on each target."""
    state.creatures[caster].concentration = Concentration(spell="bless_test")
    for target in targets:
        state.creatures[target].conditions.append(
            ActiveCondition(condition="blessed", source="bless_test", caster=caster, concentration=True)
        )


def test_casting_sets_concentration_and_links_the_instances(
    bless_spell: Callable[..., SpellDef], concentration_game: Callable[..., GameState]
) -> None:
    state = concentration_game([bless_spell()])
    state, _ = apply(state, CastChoice(spell="bless_test", slot=1, targets=["aria", "bram"]))
    assert state.creatures["wren"].concentration == Concentration(spell="bless_test", ends_round=11)
    assert _blessed(state) == ["aria", "bram"]
    assert all(c.concentration and c.caster == "wren" for c in state.creatures["aria"].conditions)


@pytest.mark.parametrize(
    ("damage", "roll", "dc", "keeps"),
    [(5, FAIL, 10, False), (22, FAIL, 11, False), (22, PASS, 11, True)],
    ids=["min_dc", "half_damage_dc", "saved"],
)
def test_damage_forces_a_concentration_save(
    damage: int,
    roll: int,
    dc: int,
    keeps: bool,
    bless_spell: Callable[..., SpellDef],
    concentration_game: Callable[..., GameState],
) -> None:
    state = concentration_game([bless_spell()], [roll])
    state, _ = apply(state, CastChoice(spell="bless_test", slot=1, targets=["aria", "bram"]))
    events: list[Event] = []
    take_damage(state, state.creatures["wren"], damage, False, events)
    (save,) = [event for event in events if isinstance(event, SavingThrowRolled)]
    assert (save.ability, save.dc, save.purpose) == ("con", dc, "concentration")
    if keeps:
        assert (_endings(events), _blessed(state)) == ([], ["aria", "bram"])
    else:
        assert _endings(events) == [ConcentrationEnded(actor="wren", spell="bless_test", reason="damage")]
        assert (state.creatures["wren"].concentration, _blessed(state)) == (None, [])


def test_new_concentration_spell_ends_the_old(
    bless_spell: Callable[..., SpellDef], concentration_game: Callable[..., GameState]
) -> None:
    ward = bless_spell("ward_test", effects=[{**BLESSED, "condition": "warded"}])
    state = concentration_game([bless_spell(), ward])
    state, _ = apply(state, CastChoice(spell="bless_test", slot=1, targets=["aria", "bram"]))
    for _ in MEMBERS:  # a full round, back to the caster
        state, _ = apply(state, SimpleChoice(type="end_turn"))
    state, events = apply(state, CastChoice(spell="ward_test", slot=1, targets=["aria"]))
    assert _endings(events) == [ConcentrationEnded(actor="wren", spell="bless_test", reason="new_spell")]
    assert state.creatures["wren"].concentration == Concentration(spell="ward_test", ends_round=12)
    assert _blessed(state) == []
    assert [c.condition for c in state.creatures["aria"].conditions] == ["warded"]


@pytest.mark.parametrize(
    ("caster", "other", "reason"), [("wren", "wolf", "incapacitated"), ("wolf", "wren", "dead")], ids=["down", "dead"]
)
def test_downed_caster_loses_concentration(
    caster: str,
    other: str,
    reason: ConcentrationReason,
    bless_spell: Callable[..., SpellDef],
    concentration_game: Callable[..., GameState],
) -> None:
    state = concentration_game([bless_spell()])
    _link(state, caster, ["aria", "bram"])
    events: list[Event] = []
    downed = state.creatures[caster]
    take_damage(state, downed, downed.hp, False, events)
    assert [e for e in events if isinstance(e, SavingThrowRolled)] == []
    assert _endings(events) == [ConcentrationEnded(actor=caster, spell="bless_test", reason=reason)]
    assert (downed.concentration, _blessed(state)) == (None, [])


def test_paralysis_ends_concentration(
    bless_spell: Callable[..., SpellDef], concentration_game: Callable[..., GameState]
) -> None:
    state = concentration_game([bless_spell()])
    _link(state, "wren", ["aria"])
    events: list[Event] = []
    add_condition(state, state.creatures["wren"], ActiveCondition(condition="paralyzed", source="hold"), events)
    assert [e.reason for e in _endings(events)] == ["incapacitated"]
    assert _blessed(state) == []


@pytest.mark.parametrize(("roll", "ends"), [(PASS, True), (FAIL, False)], ids=["all_saved", "one_failed"])
def test_all_targets_save_clears_concentration(
    roll: int, ends: bool, bless_spell: Callable[..., SpellDef], concentration_game: Callable[..., GameState]
) -> None:
    hex_spell = bless_spell(
        target={"type": "creature"},
        save={"ability": "wis"},
        effects=[{**BLESSED, "condition": "hexed"}],
    )
    state = concentration_game([hex_spell], [roll])
    state, events = apply(state, CastChoice(spell="bless_test", slot=1, targets=["wolf"]))
    assert [e.reason for e in _endings(events)] == (["no_targets"] if ends else [])
    assert (state.creatures["wren"].concentration is None) == ends


def test_last_target_saving_ends_concentration(
    bless_spell: Callable[..., SpellDef], concentration_game: Callable[..., GameState]
) -> None:
    hold = bless_spell(
        target={"type": "creature"},
        effects=[{"type": "apply_condition", "condition": "paralyzed", "repeat_save": {"ability": "wis"}}],
    )
    state = concentration_game([hold], [PASS])
    state, _ = apply(state, CastChoice(spell="bless_test", slot=1, targets=["wolf"]))
    assert state.creatures["wren"].concentration is not None
    events: list[Event] = []
    turn_boundary(state, state.creatures["wolf"], "end", events)
    assert [e.reason for e in _endings(events)] == ["no_targets"]
    assert state.creatures["wolf"].conditions == []


def test_expiry_ends_concentration(
    bless_spell: Callable[..., SpellDef], concentration_game: Callable[..., GameState]
) -> None:
    state = concentration_game([bless_spell()])
    state, _ = apply(state, CastChoice(spell="bless_test", slot=1, targets=["aria", "bram"]))
    state.round = 11
    events: list[Event] = []
    turn_boundary(state, state.creatures["wren"], "start", events)
    assert [e.reason for e in _endings(events)] == ["expired"]
    assert state.creatures["wren"].concentration is None


@pytest.mark.parametrize(("wall", "shown"), [(".", True), ("#", False)], ids=["known", "unknown"])
def test_concentration_ended_is_hidden_without_the_caster(
    wall: str, shown: bool, bless_spell: Callable[..., SpellDef], concentration_game: Callable[..., GameState]
) -> None:
    rows = ["#######", f"#.{wall}...#", "#######"]
    state = concentration_game(
        [bless_spell()],
        members=[("a", "wren", "character", "wren", (1, 1)), ("b", "wolf", "monster", "wolf", (5, 1))],
        rows=rows,
    )
    ended = ConcentrationEnded(actor="wolf", spell="bless_test", reason="damage")
    assert (ended in party_events(state, state, "a", [ended])) == shown


def test_curing_one_target_keeps_concentration_for_the_others(
    bless_spell: Callable[..., SpellDef], concentration_game: Callable[..., GameState]
) -> None:
    state = concentration_game([bless_spell()])
    state, _ = apply(state, CastChoice(spell="bless_test", slot=1, targets=["aria", "bram"]))
    events: list[Event] = []
    effect = RemoveConditionEffect(type="remove_condition", conditions=["blessed"])
    apply_effects(state, state.creatures["wren"], state.creatures["aria"], [effect], "cure", events)
    assert _blessed(state) == ["bram"]
    assert state.creatures["wren"].concentration is not None
    assert _endings(events) == []


def test_concentration_needs_a_creature_or_self_target(bless_spell: Callable[..., SpellDef]) -> None:
    with pytest.raises(ValidationError, match="concentration needs"):
        bless_spell(target={"type": "cell"})


def test_killing_the_only_target_ends_concentration(
    bless_spell: Callable[..., SpellDef], concentration_game: Callable[..., GameState]
) -> None:
    state = concentration_game([bless_spell()])
    _link(state, "wren", ["wolf"])
    events: list[Event] = []
    take_damage(state, state.creatures["wolf"], 999, False, events)
    assert [(event.actor, event.reason) for event in _endings(events)] == [("wren", "no_targets")]
    assert state.creatures["wren"].concentration is None


def test_killing_one_of_two_targets_keeps_concentration(
    bless_spell: Callable[..., SpellDef], concentration_game: Callable[..., GameState]
) -> None:
    state = concentration_game([bless_spell()])
    _link(state, "wren", ["aria", "bram"])
    events: list[Event] = []
    take_damage(state, state.creatures["aria"], 999, False, events)
    assert _endings(events) == []
    assert state.creatures["wren"].concentration is not None
    assert _blessed(state) == ["bram"]
