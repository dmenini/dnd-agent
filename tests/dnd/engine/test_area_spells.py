from collections.abc import Callable

import pytest

from dnd.content import Cell, ContentDB, SpellDef
from dnd.engine import apply, load_game, new_game, party_events, save_game
from dnd.engine.choices import AimChoice, AimOption, CastChoice, CastOption, IllegalChoice, SimpleChoice, SimpleOption
from dnd.engine.events import (
    UNKNOWN,
    DamageDealt,
    Event,
    Pushed,
    ReactionOffered,
    ResourceSpent,
    SavingThrowRolled,
    SpellCast,
    Teleported,
)
from dnd.engine.spells import aim_option, hit_cells
from dnd.engine.state import GameState

Arena = Callable[..., tuple[GameState, list[Event]]]

# Column x = 8 is a wall: the party in the left room never sees the right room.
ROWS = [
    "##############",
    "#.......#....#",
    "#.......#....#",
    "#.......#....#",
    "#.......#....#",
    "#.......#....#",
    "##############",
]
WREN = ("a", "wren", "character", "wren", (2, 3))
ARIA = ("a", "aria", "character", "aria", (3, 3))
BRAM = ("a", "bram", "character", "bram", (1, 1))
HIDDEN_WOLF = ("b", "hidden_wolf", "monster", "wolf", (11, 3))
SHATTER_AT = (6, 3)
FAIL = 1
PASS = 20
WOLF_HP = 11


def _wolf(wolf_id: str, at: Cell) -> tuple[str, str, str, str, Cell]:
    return ("b", wolf_id, "monster", "wolf", at)


def _first(count: int) -> list[int]:
    """Initiative rolls that make the first member act first."""
    return [20, *[1] * (count - 1)]


def _durable(content: ContentDB) -> dict:
    return {"wolf": content.monsters["wolf"].model_copy(update={"hp": 100})}


def _of[T](events: list[Event], kind: type[T]) -> list[T]:
    return [event for event in events if isinstance(event, kind)]


def _aim(state: GameState) -> AimOption:
    assert state.pending is not None
    return next(option for option in state.pending.options if isinstance(option, AimOption))


def _spell(state: GameState, spell_id: str) -> SpellDef:
    return next(spell for spell in state.creatures["wren"].spells if spell.id == spell_id)


def test_cast_area_opens_aim_step(arena: Arena) -> None:
    state, _ = arena(ROWS, [WREN, _wolf("wolf_1", SHATTER_AT)], forced_rolls=_first(2))
    after, events = apply(state, CastChoice(spell="shatter", slot=2))
    assert after.pending is not None
    assert after.pending.kind == "aim"
    assert after.pending.options[1] == SimpleOption(type="cancel", label="Cancel", cost="free")
    assert (_aim(after).spell, _aim(after).slot) == ("shatter", 2)
    assert _aim(after).name == "Shatter"
    assert after.cast_in_progress is not None
    assert events == []
    assert after.creatures["wren"].resources == state.creatures["wren"].resources
    assert after.creatures["wren"].budget == state.creatures["wren"].budget


def test_cancel_spends_nothing_and_replays(arena_content: Callable[..., ContentDB]) -> None:
    content = arena_content(ROWS, [WREN, _wolf("wolf_1", SHATTER_AT)])
    starts = (new_game(content, "arena", seed)[0] for seed in range(1, 50))
    state = next(start for start in starts if start.pending is not None and start.pending.actor == "wren")
    aiming, _ = apply(state, CastChoice(spell="shatter", slot=2))
    after, events = apply(aiming, SimpleChoice(type="cancel"))
    assert events == []
    assert after.cast_in_progress is None
    assert after.pending == state.pending
    assert after.creatures == state.creatures
    assert load_game(save_game(after), content) == after
    recast, _ = apply(after, CastChoice(spell="shatter", slot=2))
    final, events = apply(recast, AimChoice(at=SHATTER_AT))
    assert len(_of(events, SpellCast)) == 1
    assert final.creatures["wren"].resources["spell_slot_2"] == state.creatures["wren"].resources["spell_slot_2"] - 1
    assert [type(choice) for choice in final.history[-4:]] == [CastChoice, SimpleChoice, CastChoice, AimChoice]
    assert load_game(save_game(final), content) == final


def test_cancel_is_only_offered_in_the_aim_step(arena: Arena) -> None:
    state, _ = arena(ROWS, [WREN, _wolf("wolf_1", SHATTER_AT)], forced_rolls=_first(2))
    with pytest.raises(IllegalChoice):
        apply(state, SimpleChoice(type="cancel"))
    with pytest.raises(IllegalChoice):
        apply(state, AimChoice(at=SHATTER_AT))


def test_shatter_rolls_damage_once_and_halves_on_save(arena: Arena, content: ContentDB) -> None:
    members = [WREN, _wolf("wolf_1", SHATTER_AT), _wolf("wolf_2", (7, 3))]
    state, _ = arena(ROWS, members, forced_rolls=[*_first(3), 4, 4, 4, FAIL, PASS], monsters=_durable(content))
    state, _ = apply(state, CastChoice(spell="shatter", slot=2))
    state, events = apply(state, AimChoice(at=SHATTER_AT))
    assert [type(event) for event in events[:2]] == [SpellCast, ResourceSpent]
    saves = _of(events, SavingThrowRolled)
    assert [(save.actor, save.dc, save.success) for save in saves] == [("wolf_1", 13, False), ("wolf_2", 13, True)]
    dealt = _of(events, DamageDealt)
    assert [(event.target, event.amount, event.dice) for event in dealt] == [
        ("wolf_1", 12, [4, 4, 4]),
        ("wolf_2", 6, [4, 4, 4]),
    ]
    assert state.dice.counter == 3 + 3 + 2
    wren = state.creatures["wren"]
    assert (wren.resources["spell_slot_2"], wren.budget.actions, wren.budget.cast_leveled_action_spell) == (1, 0, True)
    assert state.cast_in_progress is None
    assert state.pending is not None
    assert state.pending.kind == "turn"


@pytest.mark.parametrize(("sculpt", "hit"), [([], True), (["wren"], False)])
def test_caster_in_own_sphere(arena: Arena, sculpt: list[str], hit: bool) -> None:
    state, _ = arena(ROWS, [WREN, _wolf("wolf_1", (9, 1))], forced_rolls=[*_first(2), 4, 4, 4, FAIL])
    state, _ = apply(state, CastChoice(spell="shatter", slot=2))
    state, events = apply(state, AimChoice(at=(3, 3), sculpt=sculpt))
    wren = state.creatures["wren"]
    assert [save.actor for save in _of(events, SavingThrowRolled)] == (["wren"] if hit else [])
    assert (wren.hp < wren.max_hp) is hit


def test_sculpt_protects_ally(arena: Arena) -> None:
    members = [WREN, ARIA, _wolf("wolf_1", (4, 3))]
    state, _ = arena(ROWS, members, forced_rolls=[*_first(3), 2, 2, 2, FAIL])
    state, _ = apply(state, CastChoice(spell="burning_hands", slot=1))
    assert _aim(state).sculpt_max == 2
    state, events = apply(state, AimChoice(at=(3, 3), sculpt=["aria"]))
    assert [save.actor for save in _of(events, SavingThrowRolled)] == ["wolf_1"]
    assert [(event.target, event.amount) for event in _of(events, DamageDealt)] == [("wolf_1", 6)]
    assert state.creatures["aria"].hp == state.creatures["aria"].max_hp


@pytest.mark.parametrize("sculpt", [["ghost"], ["aria", "aria"], ["aria", "bram", "wolf_1", "wren"], ["hidden_wolf"]])
def test_sculpt_rejects_bad_ids(arena: Arena, sculpt: list[str]) -> None:
    members = [WREN, ARIA, BRAM, _wolf("wolf_1", SHATTER_AT), HIDDEN_WOLF]
    state, _ = arena(ROWS, members, forced_rolls=_first(5))
    state, _ = apply(state, CastChoice(spell="shatter", slot=2))
    assert _aim(state).sculpt_max == 3
    with pytest.raises(IllegalChoice):
        apply(state, AimChoice(at=SHATTER_AT, sculpt=sculpt))


def test_aim_must_be_offered(arena: Arena) -> None:
    state, _ = arena(ROWS, [WREN, _wolf("wolf_1", SHATTER_AT)], forced_rolls=_first(2))
    state, _ = apply(state, CastChoice(spell="shatter", slot=2))
    with pytest.raises(IllegalChoice):
        apply(state, AimChoice(at=(11, 3)))  # behind the wall


def test_thunderwave_pushes_on_failed_save(arena: Arena) -> None:
    state, _ = arena(ROWS, [WREN, _wolf("wolf_1", (4, 3))], forced_rolls=[*_first(2), 1, 1, FAIL])
    state, _ = apply(state, CastChoice(spell="thunderwave", slot=1))
    state, events = apply(state, AimChoice(at=(3, 3)))
    pushed = _of(events, Pushed)
    assert [(event.actor, event.by, event.path) for event in pushed] == [("wolf_1", "wren", [(5, 3), (6, 3)])]
    assert state.creatures["wolf_1"].position == (6, 3)
    assert state.creatures["wolf_1"].hp == WOLF_HP - 2
    assert _of(events, ReactionOffered) == []


@pytest.mark.parametrize(
    ("wren_at", "wolf_at", "blocker_at", "path"),
    [
        ((5, 3), (6, 3), None, [(7, 3)]),  # the wall at x = 8
        ((2, 3), (4, 3), (6, 3), [(5, 3)]),  # another creature
        ((5, 3), (6, 4), None, [(7, 5)]),  # diagonal, then the bottom wall
    ],
)
def test_push_stops_at_wall_and_creature(
    arena: Arena, wren_at: Cell, wolf_at: Cell, blocker_at: Cell | None, path: list[Cell]
) -> None:
    members = [("a", "wren", "character", "wren", wren_at), _wolf("wolf_1", wolf_at)]
    if blocker_at is not None:
        members.append(_wolf("wolf_2", blocker_at))
    state, _ = arena(ROWS, members, forced_rolls=[*_first(len(members)), 1, 1, FAIL])
    state, _ = apply(state, CastChoice(spell="thunderwave", slot=1))
    toward = (wren_at[0] + (wolf_at[0] - wren_at[0] > 0), wren_at[1] + (wolf_at[1] - wren_at[1] > 0))
    state, events = apply(state, AimChoice(at=toward))
    assert [event.path for event in _of(events, Pushed)] == [path]
    assert state.creatures["wolf_1"].position == path[-1]


def test_misty_step_teleports_without_opportunity_attack(arena: Arena) -> None:
    wren_at = (5, 3)
    members = [("a", "wren", "character", "wren", wren_at), _wolf("wolf_1", (6, 3)), HIDDEN_WOLF]
    state, _ = arena(ROWS, members, forced_rolls=_first(3))
    state, _ = apply(state, CastChoice(spell="misty_step", slot=2))
    option = _aim(state)
    assert (option.template, option.cells) == ([], {})
    assert "6,3" not in option.aims  # a known creature stands there
    assert "5,3" not in option.aims  # the caster itself
    assert "9,3" not in option.aims  # within 30 ft, but behind the wall
    assert "2,1" in option.aims
    assert all(blocked == [] for blocked in option.aims.values())
    state, events = apply(state, AimChoice(at=(2, 1)))
    assert [type(event) for event in events] == [SpellCast, ResourceSpent, Teleported]
    assert _of(events, Teleported) == [Teleported(actor="wren", from_cell=wren_at, to=(2, 1))]
    assert _of(events, ReactionOffered) == []
    wren = state.creatures["wren"]
    assert (wren.position, wren.budget.bonus_actions, wren.budget.cast_bonus_action_spell) == ((2, 1), 0, True)


def test_aim_cells_hide_creatures(arena: Arena) -> None:
    alone, _ = arena(ROWS, [WREN, HIDDEN_WOLF], forced_rolls=_first(2))
    crowded, _ = arena(ROWS, [WREN, ARIA, _wolf("wolf_1", SHATTER_AT), HIDDEN_WOLF], forced_rolls=_first(4))
    for spell_id, slot in [("shatter", 2), ("burning_hands", 1), ("thunderwave", 1)]:
        options = [
            aim_option(state, state.creatures["wren"], _spell(state, spell_id), slot) for state in (alone, crowded)
        ]
        assert options[0] == options[1]
        dumped = options[1].model_dump_json()
        assert not any(name in dumped for name in ("wolf", "aria", "wren"))


@pytest.mark.parametrize("spell_id", ["shatter", "burning_hands", "thunderwave"])
def test_decoded_aims_match_hit_cells(arena: Arena, spell_id: str) -> None:
    state, _ = arena(ROWS, [WREN, HIDDEN_WOLF], forced_rolls=_first(2))
    wren = state.creatures["wren"]
    spell = _spell(state, spell_id)
    option = aim_option(state, wren, spell, 2)
    assert option.aims or option.cells
    for key, blocked in option.aims.items():
        origin = tuple(int(part) for part in key.split(","))
        decoded = {
            cell
            for index, (offset_x, offset_y) in enumerate(option.template)
            if index not in blocked
            and 0 <= (cell := (origin[0] + offset_x, origin[1] + offset_y))[0] < state.grid.width
            and 0 <= cell[1] < state.grid.height
        }
        assert decoded == hit_cells(state, wren, spell, origin)  # type: ignore[arg-type]
    for key, cells in option.cells.items():
        aimed = tuple(int(part) for part in key.split(","))
        assert set(cells) == hit_cells(state, wren, spell, aimed)  # type: ignore[arg-type]


def test_self_shapes_offer_one_aim_per_open_direction(arena: Arena) -> None:
    state, _ = arena(ROWS, [("a", "wren", "character", "wren", (1, 1)), HIDDEN_WOLF], forced_rolls=_first(2))
    option = aim_option(state, state.creatures["wren"], _spell(state, "burning_hands"), 1)
    assert set(option.cells) == {"2,1", "2,2", "1,2"}


def _hidden_in_right_room(state: GameState) -> GameState:
    moved = state.model_copy(deep=True)
    moved.creatures["wolf_1"].position = (11, 3)
    return moved


def test_pushed_redacted_for_other_party(arena: Arena) -> None:
    before, _ = arena(ROWS, [WREN, _wolf("wolf_1", (7, 3))])
    hidden = _hidden_in_right_room(before)
    seen_push = Pushed(actor="wolf_1", by="wren", path=[(6, 3), (5, 3)])
    unseen_push = Pushed(actor="wolf_1", by="wren", path=[(10, 3), (11, 3)])
    assert party_events(before, before, "a", [seen_push]) == [seen_push]
    assert party_events(hidden, hidden, "a", [unseen_push]) == []
    assert party_events(hidden, hidden, "b", [unseen_push]) == [unseen_push]
    half_seen = Pushed(actor="wolf_1", by="wren", path=[(7, 3), (9, 3)])
    assert party_events(hidden, hidden, "a", [half_seen]) == [
        Pushed(actor=UNKNOWN, by="wren", path=[(7, 3)]),
    ]


def test_teleported_redacted_for_other_party(arena: Arena) -> None:
    before, _ = arena(ROWS, [WREN, _wolf("wolf_1", (7, 3))])
    hidden = _hidden_in_right_room(before)
    out_of_sight = Teleported(actor="wolf_1", from_cell=(7, 3), to=(11, 3))
    assert party_events(before, hidden, "a", [out_of_sight]) == [
        Teleported(actor="wolf_1", from_cell=(7, 3), to=None),
    ]
    behind_wall = Teleported(actor="wolf_1", from_cell=(10, 3), to=(11, 3))
    assert party_events(hidden, hidden, "a", [behind_wall]) == []
    assert party_events(hidden, hidden, "b", [behind_wall]) == [behind_wall]


# A wall at x = 3 hides the right side from a caster at (1, 1); an ally at (6, 3) sees both sides.
SHADOW_ROWS = [
    "##########",
    "#..#.....#",
    "#..#.....#",
    "#........#",
    "##########",
]
SHADOW_CASTER = ("a", "wren", "character", "wren", (1, 1))
SHADOW_ALLY = ("a", "aria", "character", "aria", (6, 3))


def test_misty_step_needs_the_casters_own_sight(arena: Arena) -> None:
    state, _ = arena(SHADOW_ROWS, [SHADOW_CASTER, SHADOW_ALLY, _wolf("wolf_1", (8, 3))], forced_rolls=_first(3))
    state, _ = apply(state, CastChoice(spell="misty_step", slot=2))
    aims = _aim(state).aims
    assert "5,1" not in aims  # the ally sees it, the caster does not
    assert "2,2" in aims


def test_sculpt_needs_the_casters_own_sight(arena: Arena) -> None:
    members = [SHADOW_CASTER, SHADOW_ALLY, _wolf("wolf_1", (5, 1))]
    state, _ = arena(SHADOW_ROWS, members, forced_rolls=_first(3))
    state, _ = apply(state, CastChoice(spell="shatter", slot=2))
    with pytest.raises(IllegalChoice):
        apply(state, AimChoice(at=(2, 2), sculpt=["wolf_1"]))


def _offered_spells(state: GameState) -> set[str]:
    assert state.pending is not None
    return {option.spell for option in state.pending.options if isinstance(option, CastOption)}


@pytest.mark.parametrize(
    ("first", "flags", "offered", "withheld"),
    [
        ("magic_missile", (False, True), set(), "misty_step"),  # the action is spent too
        ("misty_step", (True, False), {"fire_bolt"}, "magic_missile"),
    ],
)
def test_real_casts_set_the_budget_flags(
    arena: Arena, first: str, flags: tuple[bool, bool], offered: set[str], withheld: str
) -> None:
    state, _ = arena(ROWS, [WREN, _wolf("wolf_1", (5, 3))], forced_rolls=_first(2))
    assert {"misty_step", "magic_missile", "fire_bolt"} <= _offered_spells(state)
    if first == "misty_step":
        state, _ = apply(state, CastChoice(spell=first, slot=2))
        state, _ = apply(state, AimChoice(at=(2, 1)))
    else:
        state, _ = apply(state, CastChoice(spell=first, slot=1, targets=["wolf_1"] * 3))
    budget = state.creatures["wren"].budget
    assert (budget.cast_bonus_action_spell, budget.cast_leveled_action_spell) == flags
    spells = _offered_spells(state)
    assert offered <= spells
    assert withheld not in spells
