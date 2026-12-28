import time
from collections.abc import Callable

import pytest

from dnd.content import ContentDB, EncounterDef, MapDef, MemberDef, PartyDef, SpellDef
from dnd.engine import new_game
from dnd.engine.areas import area_cells
from dnd.engine.geometry import line_of_sight
from dnd.engine.options import turn_options
from dnd.engine.spells import aim_option
from dnd.engine.state import GameState, TurnBudget

# Generous limits (3x the spec targets): they catch large regressions without being flaky.
TURN_OPTIONS_RATIO = 3 * 1.1
AIM_MAX_SECONDS = 3 * 0.050
AIM_MAX_BYTES = 30_000  # the spec target itself: off-map cells are not listed
RUNS = 20

OPEN_ROWS = ["." * 40] * 40
FIREBALL_LIKE = SpellDef.model_validate(
    {
        "id": "test_fireball",
        "name": "Test Fireball",
        "description": "A 20 ft sphere at long range, to measure the aim step.",
        "level": 2,
        "school": "evocation",
        "cost": "action",
        "range_ft": 150,
        "target": {"type": "area", "shape": "sphere", "size_ft": 20, "origin": "point"},
        "save": {"ability": "dex"},
        "damage": {"amount": "8d6", "damage_type": "fire"},
    }
)


def _fastest(run: Callable[[], object]) -> float:
    timings = []
    for _ in range(RUNS):
        start = time.perf_counter()
        run()
        timings.append(time.perf_counter() - start)
    return min(timings)


def _ready(state: GameState, *creature_ids: str) -> GameState:
    """Give each creature a fresh turn budget, as at the start of its turn."""
    ready = state.model_copy(deep=True)
    for creature_id in creature_ids:
        creature = ready.creatures[creature_id]
        creature.budget = TurnBudget(movement_left_ft=creature.speed_ft)
    return ready


@pytest.mark.perf
def test_turn_options_cost_close_to_fighter(content: ContentDB) -> None:
    start, _ = new_game(content, "wolf_pack", 1)
    state = _ready(start, "wren", "aria")
    wren, aria = state.creatures["wren"], state.creatures["aria"]
    wizard = _fastest(lambda: turn_options(state, wren))
    fighter = _fastest(lambda: turn_options(state, aria))
    print(f"turn_options: wizard {wizard * 1000:.2f} ms, fighter {fighter * 1000:.2f} ms")
    assert wizard <= fighter * TURN_OPTIONS_RATIO


def _open_map_content(content: ContentDB) -> ContentDB:
    """The 40 x 40 open map with a copy of Wren who knows only the test spell, and one wolf far away."""
    caster = content.characters["wren"].model_copy(update={"id": "fireballer", "spells": [FIREBALL_LIKE.id]})
    parties = [
        PartyDef(
            id="a", name="a", members=[MemberDef(id="fireballer", kind="character", ref="fireballer", at=(20, 20))]
        ),
        PartyDef(id="b", name="b", members=[MemberDef(id="wolf", kind="monster", ref="wolf", at=(39, 39))]),
    ]
    return content.extend(
        spells={FIREBALL_LIKE.id: FIREBALL_LIKE},
        characters={"fireballer": caster},
        maps={"open": MapDef(id="open", rows=OPEN_ROWS)},
        encounters={"open": EncounterDef(id="open", map="open", parties=parties)},
    )


def test_fireball_like_aim_step_is_small(content: ContentDB) -> None:
    state, _ = new_game(_open_map_content(content), "open", 1)
    dumped = aim_option(state, state.creatures["fireballer"], FIREBALL_LIKE, 2).model_dump_json()
    assert len(dumped) < AIM_MAX_BYTES


@pytest.mark.perf
def test_fireball_like_aim_step_is_fast(content: ContentDB) -> None:
    state, _ = new_game(_open_map_content(content), "open", 1)
    caster = state.creatures["fireballer"]
    line_of_sight.cache_clear()
    area_cells.cache_clear()
    start = time.perf_counter()
    aim_option(state, caster, FIREBALL_LIKE, 2)
    cold = time.perf_counter() - start
    print(f"aim step: {cold * 1000:.1f} ms cold")
    assert cold < AIM_MAX_SECONDS
