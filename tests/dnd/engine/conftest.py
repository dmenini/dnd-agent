from collections.abc import Callable
from typing import Literal

import pytest

from dnd.content import ContentDB, SpellDef, SummonEffect
from dnd.engine.durations import add_condition
from dnd.engine.state import ActiveCondition, Creature, GameState

CONCEALED_ROWS = ["#######", "#,....#", "#######"]
BRAM_AND_WOLF = [("a", "bram", "character", "bram", (1, 1)), ("b", "wolf", "monster", "wolf", (5, 1))]
BRAM_FIRST = [20, 1]
FOUND_ROLL = 15
MISS_ROLL = 1
NEVER_FOUND_DC = 100

Hider = Callable[[GameState, str, int], None]


@pytest.fixture
def stealthy_content(arena_content: Callable[..., ContentDB]) -> Callable[[list[str]], ContentDB]:
    """The arena of bram and a wolf on `rows`, with bram trained in stealth."""

    def build(rows: list[str]) -> ContentDB:
        content = arena_content(rows, BRAM_AND_WOLF)
        bram = content.characters["bram"].model_copy(update={"skills": ["stealth"]})
        return content.extend(characters={"bram": bram})

    return build


@pytest.fixture
def hidden() -> Hider:
    """Hides a creature with the given stealth DC."""

    def hide(state: GameState, creature_id: str, stealth_dc: int) -> None:
        creature = state.creatures[creature_id]
        add_condition(
            state, creature, ActiveCondition(condition="hidden", source=creature_id, stealth_dc=stealth_dc), []
        )

    return hide


ROWS = ["#######", "#.....#", "#.....#", "#.....#", "#######"]
MEMBERS = [("heroes", "wren", "character", "wren", (1, 1)), ("foes", "wolf", "monster", "wolf", (5, 3))]
SPELL_ID = "call_pack"
WREN_SPELL_ATTACK = 5
WREN_WIS_MOD = 1

Control = Literal["own_turn", "commanded"]
Summoner = Callable[..., tuple[GameState, Creature, SpellDef, SummonEffect]]


@pytest.fixture
def summoner(make_spell: Callable[..., SpellDef], wren_game: Callable[..., GameState]) -> Summoner:
    """A game where Wren knows a summon spell. Returns the state, Wren, the spell and its summon effect."""

    def build(
        control: Control = "own_turn",
        count: int = 1,
        target: str = "self",
        concentration: bool = True,
        **summon_fields: object,
    ) -> tuple[GameState, Creature, SpellDef, SummonEffect]:
        summon = {
            "type": "summon",
            "monster": "wolf",
            "control": control,
            "count": count,
            "until": {"type": "rounds", "rounds": 10},
            **summon_fields,
        }
        spell = make_spell(
            SPELL_ID, level=1, concentration=concentration, range_ft=30, target={"type": target}, effects=[summon]
        )
        state = wren_game([spell], MEMBERS, rows=ROWS)
        effect = spell.effects[0]
        assert isinstance(effect, SummonEffect)
        return state, state.creatures["wren"], spell, effect

    return build
