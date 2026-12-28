from collections.abc import Callable

import pytest

from dnd.content import ConditionDef, ContentDB, SpellDef
from dnd.engine import apply, new_game
from dnd.engine.choices import AttackChoice, AttackOption, CastChoice, IllegalChoice, MoveChoice, SimpleChoice
from dnd.engine.durations import add_condition
from dnd.engine.events import AttackRolled, ConditionRemoved, Event
from dnd.engine.modifiers import Query, query
from dnd.engine.options import turn_options
from dnd.engine.profiles import attack_profiles
from dnd.engine.spells import cast_options, spell_profile
from dnd.engine.state import ActiveCondition, GameState
from dnd.engine.stats import speed_ft

Arena = Callable[..., tuple[GameState, list[Event]]]

ROWS = ["############", "#..........#", "#..........#", "#..........#", "############"]
WREN = ("a", "wren", "character", "wren", (1, 2))
ARIA = ("a", "aria", "character", "aria", (1, 2))
WOLF_NEAR = ("b", "wolf", "monster", "wolf", (2, 2))
WOLF_FAR = ("b", "wolf", "monster", "wolf", (6, 2))
FIRST_ACTOR_ROLLS = [20, 1]
HIT = 15
MISS = 2
WOLF_SPEED = 40
FROST_SLOW = 10


def _condition(condition: str) -> ActiveCondition:
    return ActiveCondition(condition=condition, source="test")


@pytest.mark.parametrize(("target_at", "auto_crit"), [((2, 2), True), ((6, 2), False)])
def test_paralyzed_target_is_auto_crit_in_melee(arena: Arena, target_at: tuple[int, int], auto_crit: bool) -> None:
    state, _ = arena(ROWS, [WREN, ("b", "wolf", "monster", "wolf", target_at)])
    state.creatures["wolf"].conditions.append(_condition("paralyzed"))
    wren = state.creatures["wren"]
    profile = spell_profile(wren, wren.spells[0], None)
    result = query(state, Query(kind="attack_roll", actor="wren", target="wolf", attack=profile))
    assert result.auto_crit is auto_crit
    assert any(item.kind == "advantage" for item in result.contributions)


def test_paralyzed_creature_cannot_act_or_move(arena: Arena) -> None:
    state, _ = arena(ROWS, [WREN, WOLF_NEAR])
    state.creatures["wren"].conditions.append(_condition("paralyzed"))
    assert speed_ft(state, state.creatures["wren"]) == 0
    assert [option.type for option in turn_options(state, state.creatures["wren"])] == ["end_turn"]


def test_poisoned_attacker_has_disadvantage(arena: Arena) -> None:
    state, _ = arena(ROWS, [ARIA, WOLF_NEAR])
    state.creatures["aria"].conditions.append(_condition("poisoned"))
    (profile, *_) = attack_profiles(state.creatures["aria"])
    result = query(state, Query(kind="attack_roll", actor="aria", target="wolf", attack=profile))
    assert [item.kind for item in result.contributions] == ["disadvantage"]


def test_ray_of_frost_slows_until_the_casters_next_turn(arena: Arena) -> None:
    state, _ = arena(ROWS, [WREN, WOLF_FAR], forced_rolls=[*FIRST_ACTOR_ROLLS, HIT, 4])
    state, _ = apply(state, CastChoice(spell="ray_of_frost", targets=["wolf"]))
    wolf = state.creatures["wolf"]
    assert [item.condition for item in wolf.conditions] == ["frost_slowed"]
    assert speed_ft(state, wolf) == WOLF_SPEED - FROST_SLOW
    state, _ = apply(state, SimpleChoice(type="end_turn"))
    assert speed_ft(state, wolf) == WOLF_SPEED - FROST_SLOW
    state, events = apply(state, SimpleChoice(type="end_turn"))
    assert state.creatures["wolf"].conditions == []
    assert ConditionRemoved(target="wolf", condition="frost_slowed") in events
    assert speed_ft(state, state.creatures["wolf"]) == WOLF_SPEED


def test_speed_never_drops_below_zero(arena: Arena) -> None:
    state, _ = arena(ROWS, [WREN, WOLF_NEAR])
    wolf = state.creatures["wolf"]
    wolf.speed_ft = 5
    wolf.conditions.append(_condition("frost_slowed"))
    assert speed_ft(state, wolf) == 0


@pytest.mark.parametrize("shocked", [True, False])
def test_shocked_creature_takes_no_opportunity_attack(arena: Arena, shocked: bool) -> None:
    members = [("a", "hero", "character", "aria", (3, 2)), ("b", "wolf", "monster", "wolf", (4, 2))]
    state, _ = arena(ROWS, members, forced_rolls=FIRST_ACTOR_ROLLS)
    if shocked:
        state.creatures["wolf"].conditions.append(_condition("shocked"))
    state, _ = apply(state, MoveChoice(to=(1, 2)))
    assert (state.pending is not None and state.pending.kind == "reaction") is not shocked
    assert (state.creatures["hero"].position == (1, 2)) is shocked


@pytest.mark.parametrize(
    ("attacker_conditions", "rolls", "expected_mode"),
    [
        ([], [HIT, MISS, 4], "advantage"),
        ([], [MISS, MISS, 4], "advantage"),
        (["poisoned"], [HIT, 4], "normal"),  # advantage and disadvantage cancel, the mark is used up all the same
    ],
    ids=["hit", "miss", "attacker-with-disadvantage"],
)
def test_guided_is_used_by_the_next_attack(
    arena: Arena, attacker_conditions: list[str], rolls: list[int], expected_mode: str
) -> None:
    state, _ = arena(ROWS, [ARIA, WOLF_NEAR], forced_rolls=[*FIRST_ACTOR_ROLLS, *rolls])
    state.creatures["wolf"].conditions.append(_condition("guided"))
    state.creatures["aria"].conditions.extend(_condition(name) for name in attacker_conditions)
    turn_options(state, state.creatures["aria"])
    assert [item.condition for item in state.creatures["wolf"].conditions] == ["guided"]
    state, events = apply(state, AttackChoice(attack="longsword", target="wolf"))
    (rolled,) = [event for event in events if isinstance(event, AttackRolled)]
    assert rolled.d20.mode == expected_mode
    assert state.creatures["wolf"].conditions == []
    assert ConditionRemoved(target="wolf", condition="guided") in events


CURE = SpellDef.model_validate(
    {
        "id": "lesser_restoration",
        "name": "Lesser Restoration",
        "description": "A test cure.",
        "level": 0,
        "school": "abjuration",
        "cost": "action",
        "range_ft": 60,
        "target": {"type": "creature", "side": "ally"},
        "effects": [{"type": "remove_condition", "conditions": ["poisoned", "paralyzed"]}],
    }
)


def _cure_game(content: ContentDB, arena_content: Callable[..., ContentDB], borne: dict[str, list[str]]) -> GameState:
    members = [WREN, ("a", "aria", "character", "aria", (2, 3)), ("b", "wolf", "monster", "wolf", (10, 2))]
    base = arena_content(ROWS, members)
    wren = base.characters["wren"].model_copy(update={"spells": ["lesser_restoration"]})
    state, _ = new_game(
        base.extend(spells={"lesser_restoration": CURE}, characters={"wren": wren}),
        "arena",
        1,
        forced_rolls=FIRST_ACTOR_ROLLS,
    )
    for creature_id, names in borne.items():
        state.creatures[creature_id].conditions.extend(_condition(name) for name in names)
    assert state.pending is not None
    state.pending = state.pending.model_copy(update={"options": turn_options(state, state.creatures["wren"])})
    return state


def test_cure_offers_only_targets_with_a_listed_condition(content: ContentDB, arena_content: Callable) -> None:
    state = _cure_game(content, arena_content, {"aria": ["poisoned", "paralyzed", "blessed"]})
    (option,) = cast_options(state, state.creatures["wren"])
    assert option.targets == ["aria"]
    assert option.cures == {"aria": ["poisoned", "paralyzed"]}
    assert option.cure_conditions == ["poisoned", "paralyzed"]


def test_cure_is_not_offered_without_a_condition_to_cure(content: ContentDB, arena_content: Callable) -> None:
    state = _cure_game(content, arena_content, {"aria": ["blessed"]})
    assert cast_options(state, state.creatures["wren"]) == []


@pytest.mark.parametrize(
    ("borne", "condition", "remaining"),
    [
        (["poisoned", "paralyzed"], "poisoned", ["paralyzed"]),
        (["poisoned", "paralyzed"], "paralyzed", ["poisoned"]),
        (["poisoned", "blessed"], None, ["blessed"]),
    ],
)
def test_cure_removes_only_the_chosen_condition(
    content: ContentDB, arena_content: Callable, borne: list[str], condition: str | None, remaining: list[str]
) -> None:
    state = _cure_game(content, arena_content, {"aria": borne})
    state, _ = apply(state, CastChoice(spell="lesser_restoration", targets=["aria"], condition=condition))
    assert [item.condition for item in state.creatures["aria"].conditions] == remaining


@pytest.mark.parametrize("condition", ["blessed", "unknown", None])
def test_cure_needs_a_condition_the_target_has(
    content: ContentDB, arena_content: Callable, condition: str | None
) -> None:
    state = _cure_game(content, arena_content, {"aria": ["poisoned", "paralyzed", "blessed"]})
    with pytest.raises(IllegalChoice):
        apply(state, CastChoice(spell="lesser_restoration", targets=["aria"], condition=condition))


FURY = ConditionDef(
    id="fury",
    name="Fury",
    description="A test condition.",
    ends_when=["unconscious"],
    bonus_attack="melee_weapon",
)
BRAM = ("a", "bram", "character", "bram", (1, 2))


WOLF_FIRST_ROLLS = [1, 20]
FuryGame = Callable[..., GameState]


@pytest.fixture
def fury_game(arena_content: Callable[..., ContentDB]) -> FuryGame:
    """The hero's turn, opened by the engine after the wolf's turn, with the hero bearing `bearer` if given."""

    def build(members: list[tuple], *, bearer: str | None) -> GameState:
        content = arena_content(ROWS, members).extend(conditions={"fury": FURY})
        state, _ = new_game(content, "arena", 1, forced_rolls=WOLF_FIRST_ROLLS)
        assert state.current_actor.id == "wolf"
        if bearer is not None:
            state.creatures[members[0][1]].conditions.append(_condition(bearer))
        state, _ = apply(state, SimpleChoice(type="end_turn"))
        assert state.current_actor.id == members[0][1]
        return state

    return build


def _bonus_options(state: GameState) -> list[AttackOption]:
    assert state.pending is not None
    return [o for o in state.pending.options if isinstance(o, AttackOption) and o.cost == "bonus_action"]


def test_ends_when_removes_on_gaining_the_listed_condition(fury_game: FuryGame) -> None:
    state = fury_game([ARIA, WOLF_NEAR], bearer="fury")
    aria = state.creatures["aria"]
    events: list[Event] = []
    add_condition(state, aria, _condition("unconscious"), events)
    assert ConditionRemoved(target="aria", condition="fury") in events
    assert [active.condition for active in aria.conditions] == ["unconscious"]


@pytest.mark.parametrize(
    ("bearer", "expected"),
    [(None, []), ("fury", [("Bonus attack with Longsword", ["wolf"])])],
    ids=["no-condition", "condition"],
)
def test_bonus_attack_offered_only_with_the_condition(
    fury_game: FuryGame, bearer: str | None, expected: list[tuple[str, list[str]]]
) -> None:
    state = fury_game([ARIA, WOLF_NEAR], bearer=bearer)
    assert [(o.label, o.targets) for o in _bonus_options(state)] == expected


def test_bonus_attack_spends_the_bonus_action(fury_game: FuryGame) -> None:
    state = fury_game([ARIA, WOLF_NEAR], bearer="fury")
    state, _ = apply(state, AttackChoice(attack="longsword", target="wolf", bonus=True))
    assert state.pending is not None
    assert (state.pending.actor, state.pending.kind) == ("aria", "turn")  # the turn is still open
    budget = state.creatures["aria"].budget
    assert (budget.actions, budget.bonus_actions, budget.attacks_made) == (1, 0, 1)
    assert _bonus_options(state) == []
    with pytest.raises(IllegalChoice):
        apply(state, AttackChoice(attack="longsword", target="wolf", bonus=True))


def test_bonus_attack_needs_a_melee_weapon(fury_game: FuryGame) -> None:
    state = fury_game([BRAM, WOLF_FAR], bearer="fury")
    assert _bonus_options(state) == []
