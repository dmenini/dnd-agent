from collections.abc import Callable, Sequence

import pytest
from pydantic import ValidationError

from dnd.content import ConditionDef, ContentDB, RemoveConditionEffect, SpellDef
from dnd.engine import apply, new_game, party_events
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
INITIATIVE = [20, 1, 1, 1]
TEST_CONDITIONS = ["blessed", "warded", "hexed"]
FAIL = 1
PASS = 20
BLESSED = {"type": "apply_condition", "condition": "blessed", "until": {"type": "rounds", "rounds": 10}}


def _spell(spell_id: str = "bless_test", **changes: object) -> SpellDef:
    base: dict[str, object] = {
        "id": spell_id,
        "name": spell_id,
        "description": "A test concentration spell.",
        "level": 1,
        "school": "enchantment",
        "cost": "action",
        "range_ft": 60,
        "target": {"type": "creatures", "count": 2, "side": "ally", "repeat": False},
        "concentration": True,
        "effects": [BLESSED],
    }
    return SpellDef.model_validate({**base, **changes})


def _game(
    arena_content: Callable[..., ContentDB],
    spells: list[SpellDef],
    forced_rolls: Sequence[int] = (),
    members: list[Member] | None = None,
    rows: list[str] | None = None,
) -> GameState:
    members = members or MEMBERS
    content = arena_content(rows or ROWS, members)
    wren = content.characters["wren"].model_copy(update={"spells": [spell.id for spell in spells]})
    conditions = {cid: ConditionDef(id=cid, name=cid, description="A test condition.") for cid in TEST_CONDITIONS}
    conditions["paralyzed"] = ConditionDef(id="paralyzed", name="Paralyzed", description="Test.", incapacitated=True)
    extended = content.extend(
        spells={spell.id: spell for spell in spells}, characters={"wren": wren}, conditions=conditions
    )
    state, _ = new_game(extended, "arena", 1, forced_rolls=[*INITIATIVE[: len(members)], *forced_rolls])
    state.creatures["wren"].hp = state.creatures["wren"].max_hp = 60
    return state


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


def test_casting_sets_concentration_and_links_the_instances(arena_content: Callable[..., ContentDB]) -> None:
    state = _game(arena_content, [_spell()])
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
    arena_content: Callable[..., ContentDB], damage: int, roll: int, dc: int, keeps: bool
) -> None:
    state = _game(arena_content, [_spell()], [roll])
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


def test_new_concentration_spell_ends_the_old(arena_content: Callable[..., ContentDB]) -> None:
    ward = _spell("ward_test", effects=[{**BLESSED, "condition": "warded"}])
    state = _game(arena_content, [_spell(), ward])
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
    arena_content: Callable[..., ContentDB], caster: str, other: str, reason: ConcentrationReason
) -> None:
    state = _game(arena_content, [_spell()])
    _link(state, caster, ["aria", "bram"])
    events: list[Event] = []
    downed = state.creatures[caster]
    take_damage(state, downed, downed.hp, False, events)
    assert [e for e in events if isinstance(e, SavingThrowRolled)] == []
    assert _endings(events) == [ConcentrationEnded(actor=caster, spell="bless_test", reason=reason)]
    assert (downed.concentration, _blessed(state)) == (None, [])


def test_paralysis_ends_concentration(arena_content: Callable[..., ContentDB]) -> None:
    state = _game(arena_content, [_spell()])
    _link(state, "wren", ["aria"])
    events: list[Event] = []
    add_condition(state, state.creatures["wren"], ActiveCondition(condition="paralyzed", source="hold"), events)
    assert [e.reason for e in _endings(events)] == ["incapacitated"]
    assert _blessed(state) == []


@pytest.mark.parametrize(("roll", "ends"), [(PASS, True), (FAIL, False)], ids=["all_saved", "one_failed"])
def test_all_targets_save_clears_concentration(arena_content: Callable[..., ContentDB], roll: int, ends: bool) -> None:
    hex_spell = _spell(
        target={"type": "creature"},
        save={"ability": "wis"},
        effects=[{**BLESSED, "condition": "hexed"}],
    )
    state = _game(arena_content, [hex_spell], [roll])
    state, events = apply(state, CastChoice(spell="bless_test", slot=1, targets=["wolf"]))
    assert [e.reason for e in _endings(events)] == (["no_targets"] if ends else [])
    assert (state.creatures["wren"].concentration is None) == ends


def test_last_target_saving_ends_concentration(arena_content: Callable[..., ContentDB]) -> None:
    hold = _spell(
        target={"type": "creature"},
        effects=[{"type": "apply_condition", "condition": "paralyzed", "repeat_save": {"ability": "wis"}}],
    )
    state = _game(arena_content, [hold], [PASS])
    state, _ = apply(state, CastChoice(spell="bless_test", slot=1, targets=["wolf"]))
    assert state.creatures["wren"].concentration is not None
    events: list[Event] = []
    turn_boundary(state, state.creatures["wolf"], "end", events)
    assert [e.reason for e in _endings(events)] == ["no_targets"]
    assert state.creatures["wolf"].conditions == []


def test_expiry_ends_concentration(arena_content: Callable[..., ContentDB]) -> None:
    state = _game(arena_content, [_spell()])
    state, _ = apply(state, CastChoice(spell="bless_test", slot=1, targets=["aria", "bram"]))
    state.round = 11
    events: list[Event] = []
    turn_boundary(state, state.creatures["wren"], "start", events)
    assert [e.reason for e in _endings(events)] == ["expired"]
    assert state.creatures["wren"].concentration is None


@pytest.mark.parametrize(("wall", "shown"), [(".", True), ("#", False)], ids=["known", "unknown"])
def test_concentration_ended_is_hidden_without_the_caster(
    arena_content: Callable[..., ContentDB], wall: str, shown: bool
) -> None:
    rows = ["#######", f"#.{wall}...#", "#######"]
    state = _game(
        arena_content,
        [_spell()],
        members=[("a", "wren", "character", "wren", (1, 1)), ("b", "wolf", "monster", "wolf", (5, 1))],
        rows=rows,
    )
    ended = ConcentrationEnded(actor="wolf", spell="bless_test", reason="damage")
    assert (ended in party_events(state, state, "a", [ended])) == shown


def test_curing_one_target_keeps_concentration_for_the_others(arena_content: Callable[..., ContentDB]) -> None:
    state = _game(arena_content, [_spell()])
    state, _ = apply(state, CastChoice(spell="bless_test", slot=1, targets=["aria", "bram"]))
    events: list[Event] = []
    effect = RemoveConditionEffect(type="remove_condition", conditions=["blessed"])
    apply_effects(state, state.creatures["wren"], state.creatures["aria"], [effect], "cure", events)
    assert _blessed(state) == ["bram"]
    assert state.creatures["wren"].concentration is not None
    assert _endings(events) == []


def test_concentration_needs_a_creature_or_self_target() -> None:
    with pytest.raises(ValidationError, match="concentration needs"):
        _spell(target={"type": "cell"})


def test_killing_the_only_target_ends_concentration(arena_content: Callable[..., ContentDB]) -> None:
    state = _game(arena_content, [_spell()])
    _link(state, "wren", ["wolf"])
    events: list[Event] = []
    take_damage(state, state.creatures["wolf"], 999, False, events)
    assert [(event.actor, event.reason) for event in _endings(events)] == [("wren", "no_targets")]
    assert state.creatures["wren"].concentration is None


def test_killing_one_of_two_targets_keeps_concentration(arena_content: Callable[..., ContentDB]) -> None:
    state = _game(arena_content, [_spell()])
    _link(state, "wren", ["aria", "bram"])
    events: list[Event] = []
    take_damage(state, state.creatures["aria"], 999, False, events)
    assert _endings(events) == []
    assert state.creatures["wren"].concentration is not None
    assert _blessed(state) == ["bram"]
