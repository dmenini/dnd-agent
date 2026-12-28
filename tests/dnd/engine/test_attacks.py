from collections.abc import Callable

import pytest

from dnd.content import ContentDB
from dnd.engine import apply
from dnd.engine.choices import AttackChoice, AttackOption, IllegalChoice
from dnd.engine.combat import saving_throw
from dnd.engine.events import (
    AttackRolled,
    ConditionAdded,
    Contribution,
    CreatureDowned,
    DamageDealt,
    Event,
    SavingThrowRolled,
)
from dnd.engine.state import ActiveCondition, GameState

Arena = Callable[..., tuple[GameState, list[Event]]]

ROWS = ["########", "#......#", "#......#", "#......#", "########"]
MELEE = [("a", "hero", "character", "aria", (2, 2)), ("b", "wolf", "monster", "wolf", (3, 2))]
HERO_FIRST = [20, 1]
WOLF_FIRST = [1, 20]
OPEN_FIELD = ["." * 40]
LONG_SHOT = [("a", "archer", "character", "bram", (0, 0)), ("b", "wolf", "monster", "wolf", (35, 0))]
WALLED = [".....", "..#..", "....."]
BLOCKED_SHOT = [("a", "archer", "character", "bram", (0, 1)), ("b", "wolf", "monster", "wolf", (4, 1))]


def _only[T](events: list[Event], kind: type[T]) -> T:
    found = [event for event in events if isinstance(event, kind)]
    assert len(found) == 1
    return found[0]


@pytest.mark.parametrize(
    ("d20", "hit", "crit"), [(1, False, False), (7, False, False), (8, True, False), (19, True, True), (20, True, True)]
)
def test_aria_attack_outcomes_vs_wolf(arena: Arena, d20: int, hit: bool, crit: bool) -> None:
    state, _ = arena(ROWS, MELEE, forced_rolls=[*HERO_FIRST, d20, 2, 2])
    state, events = apply(state, AttackChoice(attack="longsword", target="wolf"))
    rolled = _only(events, AttackRolled)
    assert (rolled.hit, rolled.crit, rolled.target_ac) == (hit, crit, 13)
    assert rolled.total == d20 + 5
    expected_damage = (7 if crit else 5) if hit else 0
    assert state.creatures["wolf"].hp == 11 - expected_damage
    assert state.creatures["hero"].budget.actions == 0
    assert not any(isinstance(option, AttackOption) for option in state.pending.options)  # type: ignore[union-attr]


@pytest.mark.parametrize(("d20", "ac", "hit"), [(1, 5, False), (20, 30, True)])
def test_natural_rolls_ignore_armor_class(arena: Arena, content: ContentDB, d20: int, ac: int, hit: bool) -> None:
    dummy = content.monsters["wolf"].model_copy(update={"id": "dummy", "hp": 30, "ac": ac})
    members = [MELEE[0], ("b", "dummy", "monster", "dummy", (3, 2))]
    state, _ = arena(ROWS, members, forced_rolls=[*HERO_FIRST, d20, 2, 2], monsters={"dummy": dummy})
    _, events = apply(state, AttackChoice(attack="longsword", target="dummy"))
    rolled = _only(events, AttackRolled)
    assert rolled.total is not None
    assert rolled.target_ac is not None
    assert (rolled.total >= rolled.target_ac) is not hit
    assert (rolled.target_ac, rolled.hit) == (ac, hit)


def test_crit_doubles_damage_dice(arena: Arena) -> None:
    state, _ = arena(ROWS, MELEE, forced_rolls=[*HERO_FIRST, 20, 4, 6])
    _, events = apply(state, AttackChoice(attack="longsword", target="wolf"))
    dealt = _only(events, DamageDealt)
    assert (dealt.amount, dealt.raw_amount, dealt.dice, dealt.adjustment) == (13, 13, [4, 6], "none")
    assert (dealt.source, dealt.damage_type) == ("hero", "slashing")
    assert dealt.contributions == [Contribution(source="str_mod", kind="add", value=3)]


def test_attack_options_list_targets_in_reach(arena: Arena) -> None:
    state, _ = arena(ROWS, MELEE, forced_rolls=HERO_FIRST)
    assert state.pending is not None
    attacks = [option for option in state.pending.options if isinstance(option, AttackOption)]
    assert attacks == [AttackOption(label="Attack with Longsword", attack="longsword", targets=["wolf"])]


def test_ranged_long_range_has_disadvantage(arena: Arena) -> None:
    state, _ = arena(OPEN_FIELD, LONG_SHOT, forced_rolls=[*HERO_FIRST, 15, 3])
    _, events = apply(state, AttackChoice(attack="longbow", target="wolf"))
    rolled = _only(events, AttackRolled)
    assert Contribution(source="long_range", kind="disadvantage") in rolled.contributions
    assert (rolled.d20.mode, rolled.d20.kept) == ("disadvantage", 3)
    assert rolled.total == 3 + 3 + 2 + 2  # dex, proficiency, archery
    assert not rolled.hit


def test_ranged_within_normal_range_has_no_disadvantage(arena: Arena) -> None:
    state, _ = arena(OPEN_FIELD, LONG_SHOT, forced_rolls=[*HERO_FIRST, 15])
    state.creatures["wolf"].position = (30, 0)
    _, events = apply(state, AttackChoice(attack="longbow", target="wolf"))
    assert _only(events, AttackRolled).d20.mode == "normal"


def test_ranged_with_adjacent_enemy_has_disadvantage(arena: Arena) -> None:
    state, _ = arena(OPEN_FIELD, LONG_SHOT, forced_rolls=[*HERO_FIRST, 15, 3])
    state.creatures["wolf"].position = (1, 0)
    _, events = apply(state, AttackChoice(attack="longbow", target="wolf"))
    rolled = _only(events, AttackRolled)
    assert Contribution(source="hostile_adjacent", kind="disadvantage") in rolled.contributions
    assert rolled.d20.mode == "disadvantage"


def test_unconscious_adjacent_enemy_does_not_impose_disadvantage(arena: Arena) -> None:
    members = [*LONG_SHOT, ("b", "sleeper", "monster", "bandit", (1, 1))]
    state, _ = arena([*OPEN_FIELD, "." * 40], members, forced_rolls=[20, 1, 1, 15])
    state.creatures["wolf"].position = (30, 0)
    state.creatures["sleeper"].conditions.append(ActiveCondition(condition="unconscious", source="t"))
    _, events = apply(state, AttackChoice(attack="longbow", target="wolf"))
    assert _only(events, AttackRolled).d20.mode == "normal"


def test_no_line_of_sight_no_ranged_target(arena: Arena) -> None:
    state, _ = arena(WALLED, BLOCKED_SHOT, forced_rolls=HERO_FIRST)
    assert state.pending is not None
    assert not any(isinstance(option, AttackOption) for option in state.pending.options)
    with pytest.raises(IllegalChoice):
        apply(state, AttackChoice(attack="longbow", target="wolf"))


@pytest.mark.parametrize(
    ("field", "amount", "adjustment"),
    [("resistances", 3, "resisted"), ("vulnerabilities", 14, "vulnerable"), ("immunities", 0, "immune")],
)
def test_damage_adjustments(arena: Arena, content: ContentDB, field: str, amount: int, adjustment: str) -> None:
    dummy = content.monsters["wolf"].model_copy(update={"id": "dummy", "hp": 30, field: ["slashing"]})
    members = [MELEE[0], ("b", "dummy", "monster", "dummy", (3, 2))]
    state, _ = arena(ROWS, members, forced_rolls=[*HERO_FIRST, 15, 4], monsters={"dummy": dummy})
    state, events = apply(state, AttackChoice(attack="longsword", target="dummy"))
    dealt = _only(events, DamageDealt)
    assert (dealt.amount, dealt.raw_amount, dealt.adjustment) == (amount, 7, adjustment)
    assert state.creatures["dummy"].hp == 30 - amount


@pytest.mark.parametrize(("save_d20", "prone"), [(5, True), (6, False)])
def test_wolf_bite_knocks_prone_on_failed_save(arena: Arena, save_d20: int, prone: bool) -> None:
    state, _ = arena(ROWS, MELEE, forced_rolls=[*WOLF_FIRST, 15, 1, 1, save_d20])
    state, events = apply(state, AttackChoice(attack="bite", target="hero"))
    assert state.creatures["hero"].hp == 28 - 4
    save = _only(events, SavingThrowRolled)
    assert (save.actor, save.ability, save.dc, save.total, save.success) == ("hero", "str", 11, save_d20 + 5, not prone)
    conditions = [(c.condition, c.source) for c in state.creatures["hero"].conditions]
    assert conditions == ([("prone", "bite")] if prone else [])
    assert (ConditionAdded(target="hero", condition="prone") in events) == prone


def test_bite_on_prone_target_stacks_silently(arena: Arena) -> None:
    state, _ = arena(ROWS, MELEE, forced_rolls=[*WOLF_FIRST, 15, 15, 1, 1, 1])  # two d20: advantage on a prone target
    state.creatures["hero"].conditions.append(ActiveCondition(condition="prone", source="t"))
    state, events = apply(state, AttackChoice(attack="bite", target="hero"))
    assert [c.source for c in state.creatures["hero"].conditions] == ["t", "bite"]
    assert not any(isinstance(event, ConditionAdded) for event in events)


def test_monster_at_zero_hp_dies(arena: Arena) -> None:
    state, _ = arena(ROWS, MELEE, forced_rolls=[*HERO_FIRST, 15, 8])
    state, events = apply(state, AttackChoice(attack="longsword", target="wolf"))
    wolf = state.creatures["wolf"]
    assert (wolf.hp, wolf.dead) == (0, True)
    assert CreatureDowned(target="wolf", dead=True) in events


def test_character_at_zero_hp_is_not_dead(arena: Arena) -> None:
    state, _ = arena(ROWS, MELEE, forced_rolls=[*WOLF_FIRST, 15, 4, 4, 20])
    state.creatures["hero"].hp = 3
    state, events = apply(state, AttackChoice(attack="bite", target="hero"))
    hero = state.creatures["hero"]
    assert (hero.hp, hero.dead) == (0, False)
    assert CreatureDowned(target="hero", dead=False) in events


def test_auto_fail_save_still_rolls(arena: Arena) -> None:
    state, _ = arena(ROWS, MELEE, forced_rolls=[*HERO_FIRST, 20])
    hero = state.creatures["hero"]
    hero.conditions.append(ActiveCondition(condition="unconscious", source="t"))
    counter = state.dice.counter
    events: list[Event] = []
    assert not saving_throw(state, hero, "str", 1, events, purpose="effect")
    assert state.dice.counter == counter + 1
    save = _only(events, SavingThrowRolled)
    assert (save.d20.kept, save.success) == (20, False)
    assert Contribution(source="unconscious", kind="auto_fail") in save.contributions
