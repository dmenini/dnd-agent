from collections.abc import Callable

import pytest

from dnd.content import ContentDB, EncounterDef, MapDef, MemberDef, PartyDef
from dnd.engine import apply
from dnd.engine.choices import AttackChoice, AttackOption, IllegalChoice, PendingChoice, UseChoice, UseOption
from dnd.engine.events import ActionTaken, AttackRolled, Contribution, DamageDealt, Event, Healed, ResourceSpent
from dnd.engine.options import turn_options
from dnd.engine.profiles import attack_profiles
from dnd.engine.setup import new_game
from dnd.engine.state import GameState
from dnd.engine.stats import armor_class

Arena = Callable[..., tuple[GameState, list[Event]]]

ROWS = ["########", "#......#", "#......#", "#......#", "########"]
MELEE = [("a", "hero", "character", "aria", (2, 2)), ("b", "wolf", "monster", "wolf", (3, 2))]
HERO_FIRST = [20, 1]


def _custom_game(
    content: ContentDB, forced_rolls: list[int] | None = None, **changes: object
) -> tuple[GameState, list[Event]]:
    """Aria (id `hero`) with her definition changed, next to a wolf."""
    custom = content.characters["aria"].model_copy(update=changes)
    extended = content.extend(
        characters={"aria": custom},
        maps={"arena": MapDef(id="arena", rows=ROWS)},
        encounters={
            "arena": EncounterDef(
                id="arena",
                map="arena",
                parties=[
                    PartyDef(id="a", name="a", members=[MemberDef(id="hero", kind="character", ref="aria", at=(2, 2))]),
                    PartyDef(id="b", name="b", members=[MemberDef(id="wolf", kind="monster", ref="wolf", at=(3, 2))]),
                ],
            )
        },
    )
    return new_game(extended, "arena", 1, forced_rolls=forced_rolls or HERO_FIRST)


def _only[T](events: list[Event], kind: type[T]) -> T:
    found = [event for event in events if isinstance(event, kind)]
    assert len(found) == 1
    return found[0]


def _uses(state: GameState, action: str) -> list[UseOption]:
    assert state.pending is not None
    return [o for o in state.pending.options if isinstance(o, UseOption) and o.action == action]


def _attacks(state: GameState) -> list[AttackOption]:
    assert state.pending is not None
    return [o for o in state.pending.options if isinstance(o, AttackOption)]


def test_second_wind_heals_and_spends_bonus_action(arena: Arena) -> None:
    state, _ = arena(ROWS, MELEE, forced_rolls=[*HERO_FIRST, 6])
    hero = state.creatures["hero"]
    hero.hp = 10
    assert len(_uses(state, "second_wind")) == 1
    state, events = apply(state, UseChoice(action="second_wind", target="hero"))
    hero = state.creatures["hero"]
    assert hero.hp == 19
    assert (hero.budget.bonus_actions, hero.resources["second_wind"]) == (0, 0)
    assert events == [
        ResourceSpent(actor="hero", resource="second_wind", remaining=0),
        ActionTaken(actor="hero", action="second_wind"),
        Healed(target="hero", source="hero", amount=9, rolled=9, dice=[6]),
    ]
    assert _uses(state, "second_wind") == []


def _spend_second_wind_resource(state: GameState) -> None:
    """Leave the bonus action available and only empty the resource, then rebuild the options."""
    hero = state.creatures["hero"]
    hero.resources["second_wind"] = 0
    assert hero.budget.bonus_actions == 1
    state.pending = PendingChoice(actor="hero", kind="turn", options=turn_options(state, hero))


def test_second_wind_not_offered_when_spent(arena: Arena) -> None:
    state, _ = arena(ROWS, MELEE, forced_rolls=HERO_FIRST)
    assert len(_uses(state, "second_wind")) == 1
    _spend_second_wind_resource(state)
    assert _uses(state, "second_wind") == []


def test_spent_second_wind_choice_is_illegal(arena: Arena) -> None:
    state, _ = arena(ROWS, MELEE, forced_rolls=HERO_FIRST)
    _spend_second_wind_resource(state)
    before = state.model_dump()
    with pytest.raises(IllegalChoice):
        apply(state, UseChoice(action="second_wind", target="hero"))
    assert state.model_dump() == before


def test_action_surge_grants_second_attack(arena: Arena) -> None:
    state, _ = arena(ROWS, MELEE, forced_rolls=[*HERO_FIRST, 15, 2, 15, 2])
    state, _ = apply(state, AttackChoice(attack="longsword", target="wolf"))
    hero = state.creatures["hero"]
    assert hero.budget.actions == 0
    assert _attacks(state) == []
    assert len(_uses(state, "action_surge")) == 1
    state, events = apply(state, UseChoice(action="action_surge", target="hero"))
    hero = state.creatures["hero"]
    assert (hero.budget.actions, hero.resources["action_surge"]) == (1, 0)
    assert ResourceSpent(actor="hero", resource="action_surge", remaining=0) in events
    assert _uses(state, "action_surge") == []
    assert len(_attacks(state)) == 1
    state, _ = apply(state, AttackChoice(attack="longsword", target="wolf"))
    assert state.creatures["hero"].budget.actions == 0
    assert state.creatures["wolf"].hp == 11 - 5 - 5 + 1 - 1
    assert _attacks(state) == []


def test_action_surge_stacks_with_unspent_action(arena: Arena) -> None:
    state, _ = arena(ROWS, MELEE, forced_rolls=HERO_FIRST)
    state, _ = apply(state, UseChoice(action="action_surge", target="hero"))
    assert state.creatures["hero"].budget.actions == 2


def test_defense_style_only_with_armor(content: ContentDB) -> None:
    state, _ = _custom_game(content, armor=None, shield=None)
    total, contributions = armor_class(state, state.creatures["hero"])
    assert total == 11
    assert [item.source for item in contributions] == ["unarmored", "dex_mod"]
    state, _ = _custom_game(content)
    total, contributions = armor_class(state, state.creatures["hero"])
    assert total == 16 + 0 + 2 + 1
    assert "defense" in [item.source for item in contributions]


def test_heavy_armor_ignores_negative_dex(content: ContentDB) -> None:
    state, _ = _custom_game(content, abilities={**content.characters["aria"].abilities, "dex": 8})
    total, contributions = armor_class(state, state.creatures["hero"])
    assert total == 19
    assert all((item.value or 0) >= 0 for item in contributions)


@pytest.mark.parametrize(
    ("armor", "dex", "expected"),
    [("leather", 8, 10), ("leather", 16, 14), (None, 8, 9)],
)
def test_light_and_unarmored_keep_full_dex(content: ContentDB, armor: str | None, dex: int, expected: int) -> None:
    abilities = {**content.characters["aria"].abilities, "dex": dex}
    state, _ = _custom_game(
        content, armor=armor, shield=None, abilities=abilities, choices={"fighting_style": "archery"}
    )
    assert armor_class(state, state.creatures["hero"])[0] == expected


@pytest.mark.parametrize(("weapons", "add"), [(["longsword"], 2), (["longsword", "shortsword"], 0)])
def test_dueling_adds_two_to_one_handed_melee(content: ContentDB, weapons: list[str], add: int) -> None:
    state, _ = _custom_game(
        content, forced_rolls=[*HERO_FIRST, 15, 3], weapons=weapons, choices={"fighting_style": "dueling"}
    )
    _, events = apply(state, AttackChoice(attack="longsword", target="wolf"))
    dealt = _only(events, DamageDealt)
    assert dealt.amount == 3 + 3 + add
    assert [item.source for item in dealt.contributions] == ["str_mod", *(["dueling"] if add else [])]


def test_dueling_not_applied_to_two_handed_versatile_grip(content: ContentDB) -> None:
    state, _ = _custom_game(
        content, forced_rolls=[*HERO_FIRST, 15, 3], shield=None, choices={"fighting_style": "dueling"}
    )
    _, events = apply(state, AttackChoice(attack="longsword", target="wolf"))
    dealt = _only(events, DamageDealt)
    assert dealt.amount == 3 + 3  # no dueling bonus
    assert dealt.contributions == [Contribution(source="str_mod", kind="add", value=3)]
    assert attack_profiles(state.creatures["hero"])[0].damage == "1d10 + 3"


def test_longsword_uses_one_handed_dice_with_shield(content: ContentDB) -> None:
    state, _ = _custom_game(content)
    assert attack_profiles(state.creatures["hero"])[0].damage == "1d8 + 3"


def test_improved_critical_on_19(arena: Arena, content: ContentDB) -> None:
    state, _ = arena(ROWS, MELEE, forced_rolls=[*HERO_FIRST, 19, 2, 2])
    _, events = apply(state, AttackChoice(attack="longsword", target="wolf"))
    assert _only(events, AttackRolled).crit
    plain, _ = _custom_game(content, forced_rolls=[*HERO_FIRST, 19, 2, 2], subclass_id=None)
    _, events = apply(plain, AttackChoice(attack="longsword", target="wolf"))
    rolled = _only(events, AttackRolled)
    assert (rolled.hit, rolled.crit) == (True, False)
