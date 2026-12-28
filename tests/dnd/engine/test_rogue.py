from collections.abc import Callable

from dnd.engine import apply
from dnd.engine.choices import AttackChoice, SimpleChoice
from dnd.engine.events import AttackRolled, DamageDealt, Event
from dnd.engine.predicates import condition_ids
from dnd.engine.state import GameState
from dnd.engine.stats import armor_class

KESTREL_MAX_HP = 24  # 8 + con 2 + 2 * (5 + con 2)
KESTREL_AC = 14  # leather 11 + dex 3
REEDS_ROWS = ["#######", "#,....#", "#.....#", "#######"]
MEMBERS = [("a", "kestrel", "character", "kestrel", (1, 1)), ("b", "wolf", "monster", "wolf", (2, 1))]
KESTREL_FIRST = [20, 1]
STEALTH_ROLL = 15
HIT = 15
SNEAK_DICE = [4, 3]
WEAPON_DIE = 2
WOLF_HP = 80


def test_kestrel_sheet(arena: Callable[..., tuple[GameState, list[Event]]]) -> None:
    state, _ = arena(REEDS_ROWS, MEMBERS, forced_rolls=KESTREL_FIRST)
    kestrel = state.creatures["kestrel"]
    assert kestrel.max_hp == KESTREL_MAX_HP
    assert armor_class(state, kestrel)[0] == KESTREL_AC
    assert {"stealth", "perception"} <= set(kestrel.skills)
    assert set(kestrel.expertise) == {"stealth", "perception"}
    assert kestrel.bonus_simple_actions == ["dash", "disengage", "hide"]


def test_kestrel_sneaks_from_the_reeds(arena: Callable[..., tuple[GameState, list[Event]]]) -> None:
    state, _ = arena(REEDS_ROWS, MEMBERS, forced_rolls=KESTREL_FIRST)
    assert state.current_actor.id == "kestrel"
    state.creatures["wolf"].hp = WOLF_HP
    state.dice.forced.append(STEALTH_ROLL)
    state, _ = apply(state, SimpleChoice(type="hide", cost="bonus_action"))
    assert "hidden" in condition_ids(state, state.creatures["kestrel"])
    state.dice.forced.extend([HIT, HIT, *SNEAK_DICE, WEAPON_DIE])
    state, events = apply(state, AttackChoice(attack="shortsword", target="wolf"))
    roll = next(event for event in events if isinstance(event, AttackRolled))
    assert roll.d20.mode == "advantage"
    damage = [event for event in events if isinstance(event, DamageDealt)]
    assert [event.dice for event in damage] == [SNEAK_DICE, [WEAPON_DIE]]
