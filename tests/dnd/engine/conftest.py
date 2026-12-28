from collections.abc import Callable

import pytest

from dnd.content import ContentDB
from dnd.engine.durations import add_condition
from dnd.engine.state import ActiveCondition, GameState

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


from tests.dnd.conftest import SPELL_ID, WREN_SPELL_ATTACK, WREN_WIS_MOD, Control, Summoner  # noqa: E402,F401
