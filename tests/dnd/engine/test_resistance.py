from collections.abc import Callable

import pytest

from dnd.content import ConditionDef, ContentDB, DamageType
from dnd.content.schema.rules import Rule
from dnd.engine import new_game
from dnd.engine.combat import _adjust
from dnd.engine.events import Event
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
def test_adjust_combines_base_and_rule_lists(
    arena: Arena, base: Lists, rule: Lists, damage_type: DamageType, amount: int, adjustment: str
) -> None:
    state, _ = arena(ROWS, [WREN, WOLF])
    wren = state.creatures["wren"]
    wren.resistances = base.get("resistances", [])
    wren.vulnerabilities = base.get("vulnerabilities", [])
    wren.immunities = base.get("immunities", [])
    wren.rules.append(SourcedRule(source="test", rule=Rule.model_validate({"affects": "damage_taken", **rule})))
    assert _adjust(state, wren, state.creatures["wolf"], damage_type, RAW) == (amount, adjustment)


def test_condition_rule_grants_resistance(arena_content: Callable[..., ContentDB]) -> None:
    content = arena_content(ROWS, [WREN, WOLF]).extend(conditions={"warded": WARDED})
    state, _ = new_game(content, "arena", 1)
    wren = state.creatures["wren"]
    wren.conditions.append(ActiveCondition(condition="warded", source="test"))
    assert _adjust(state, wren, None, "slashing", RAW) == (5, "resisted")
