from collections.abc import Callable

import pytest

from dnd.content import ConditionDef, ContentDB, DamageType, MonsterDef
from dnd.content.schema.rules import Rule
from dnd.engine import apply, new_game
from dnd.engine.choices import AimChoice, CastChoice
from dnd.engine.combat import apply_damage, resolve_attack
from dnd.engine.events import DamageDealt, Event
from dnd.engine.profiles import attack_profiles
from dnd.engine.state import ActiveCondition, GameState, SourcedRule

Arena = Callable[..., tuple[GameState, list[Event]]]

ROWS = ["########", "#......#", "#......#", "########"]
WREN = ("a", "wren", "character", "wren", (1, 1))
WOLF = ("b", "wolf", "monster", "wolf", (2, 1))
RAW = 10
WARDED = ConditionDef(
    id="warded",
    name="Warded",
    description="Resists slashing damage",
    rules=[Rule(affects="damage_taken", resist=["slashing"])],
)

Lists = dict[str, list[DamageType]]


def _dealt(state: GameState, source: str, damage_type: DamageType) -> tuple[int, str]:
    """The amount and adjustment of RAW damage of `damage_type` that `source` deals to Wren."""
    events: list[Event] = []
    apply_damage(state, state.creatures[source], state.creatures["wren"], RAW, [], damage_type, events)
    (dealt,) = [event for event in events if isinstance(event, DamageDealt)]
    return dealt.amount, dealt.adjustment


@pytest.mark.parametrize(
    ("base", "rule", "damage_type", "amount", "adjustment"),
    [
        ({}, {}, "slashing", 10, "none"),
        ({"resistances": ["slashing"]}, {}, "slashing", 5, "resisted"),
        ({}, {"resist": ["slashing"]}, "slashing", 5, "resisted"),
        ({"vulnerabilities": ["slashing"]}, {}, "slashing", 20, "vulnerable"),
        ({"resistances": ["slashing"]}, {"vulnerable": ["slashing"]}, "slashing", 10, "none"),
        ({"vulnerabilities": ["slashing"]}, {"immune": ["slashing"]}, "slashing", 0, "immune"),
        ({"resistances": ["piercing"]}, {"resist": ["piercing"]}, "slashing", 10, "none"),
        ({}, {"resist": ["slashing"], "vulnerable": ["slashing"]}, "slashing", 10, "none"),
        ({"immunities": ["slashing"]}, {}, "slashing", 0, "immune"),
    ],
)
def test_damage_combines_base_and_rule_lists(
    arena: Arena, base: Lists, rule: Lists, damage_type: DamageType, amount: int, adjustment: str
) -> None:
    state, _ = arena(ROWS, [WREN, WOLF])
    wren = state.creatures["wren"]
    wren.resistances = base.get("resistances", [])
    wren.vulnerabilities = base.get("vulnerabilities", [])
    wren.immunities = base.get("immunities", [])
    wren.rules.append(SourcedRule(source="test", rule=Rule.model_validate({"affects": "damage_taken", **rule})))
    assert _dealt(state, "wolf", damage_type) == (amount, adjustment)


def test_condition_rule_grants_resistance(arena_content: Callable[..., ContentDB]) -> None:
    content = arena_content(ROWS, [WREN, WOLF]).extend(conditions={"warded": WARDED})
    state, _ = new_game(content, "arena", 1)
    wren = state.creatures["wren"]
    wren.conditions.append(ActiveCondition(condition="warded", source="test"))
    assert _dealt(state, "wolf", "slashing") == (5, "resisted")


HIT = 15
ARCHER = MonsterDef.model_validate(
    {
        "id": "archer",
        "name": "Archer",
        "creature_type": "humanoid",
        "ac": 10,
        "hp": 10,
        "speed_ft": 30,
        "abilities": {"str": 10, "dex": 10, "con": 10, "int": 10, "wis": 10, "cha": 10},
        "proficiency_bonus": 2,
        "attacks": [
            {"id": "stab", "name": "Stab", "kind": "melee", "to_hit": 5, "damage": "10", "damage_type": "piercing"},
            {
                "id": "arrow",
                "name": "Arrow",
                "kind": "ranged",
                "to_hit": 5,
                "normal_range_ft": 30,
                "long_range_ft": 60,
                "damage": "10",
                "damage_type": "piercing",
            },
        ],
    }
)
ARROW_WARD = Rule.model_validate(
    {"affects": "damage_taken", "resist": ["piercing"], "when": {"type": "attack_is_ranged"}}
)


@pytest.mark.parametrize(("attack", "amount"), [("arrow", 5), ("stab", 10)])
def test_damage_taken_rule_sees_the_attack(arena: Arena, attack: str, amount: int) -> None:
    archer_member = ("b", "archer", "monster", "archer", (3, 1))
    state, _ = arena(ROWS, [WREN, archer_member], monsters={"archer": ARCHER})
    wren, archer = state.creatures["wren"], state.creatures["archer"]
    wren.rules.append(SourcedRule(source="test", rule=ARROW_WARD))
    profile = next(profile for profile in attack_profiles(archer) if profile.id == attack)
    state.dice.forced.append(HIT)
    events: list[Event] = []
    resolve_attack(state, archer, wren, profile, events)
    (dealt,) = [event for event in events if isinstance(event, DamageDealt)]
    assert dealt.amount == amount


EVOCATION_WARD = Rule.model_validate(
    {"affects": "damage_taken", "resist": ["fire"], "when": {"type": "spell_school", "school": "evocation"}}
)
BURNING_HANDS_ROLLS = [20, 1, 2, 2, 2, 1]  # Wren first, three d6 of 2, the wolf fails its save


def test_damage_taken_rule_sees_the_spell(arena: Arena) -> None:
    state, _ = arena(ROWS, [WREN, WOLF], forced_rolls=BURNING_HANDS_ROLLS)
    state.creatures["wolf"].rules.append(SourcedRule(source="test", rule=EVOCATION_WARD))
    state, _ = apply(state, CastChoice(spell="burning_hands", slot=1))
    state, events = apply(state, AimChoice(at=(2, 1)))
    (dealt,) = [event for event in events if isinstance(event, DamageDealt)]
    assert (dealt.raw_amount, dealt.amount) == (6, 3)
