from collections.abc import Callable

from dnd.content import SpellDef
from dnd.engine.state import GameState

ROWS = ["######", "#....#", "#....#", "######"]
MEMBERS = [("heroes", "wren", "character", "wren", (1, 1)), ("foes", "wolf", "monster", "wolf", (4, 2))]


def test_new_game_copies_referenced_stat_blocks(
    make_spell: Callable[..., SpellDef], wren_game: Callable[..., GameState]
) -> None:
    nested = {
        "type": "save",
        "ability": "dex",
        "dc": "10",
        "on_failure": [{"type": "summon", "monster": "wolf", "control": "commanded", "until": {"type": "never"}}],
    }
    spell = make_spell("call_beast", level=1, target={"type": "cell"}, effects=[nested])
    state = wren_game([spell], MEMBERS, rows=ROWS)
    assert set(state.summon_defs) == {"wolf"}
    assert state.summon_defs["wolf"].id == "wolf"
    assert state.summon_counter == 0


def test_new_game_without_summon_spells_has_no_stat_blocks(wren_game: Callable[..., GameState]) -> None:
    assert wren_game([], MEMBERS, rows=ROWS).summon_defs == {}
