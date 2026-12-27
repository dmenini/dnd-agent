from collections.abc import Callable

from dnd.agents import NpcController, Persona, TurnPlan
from dnd.agents.wiring import npc_controllers
from dnd.content import ContentDB
from dnd.engine.events import Event
from dnd.engine.state import GameState

ROWS = ["############", "#..........#", "#..........#", "#..........#", "############"]
MEMBERS = [
    ("a", "aria", "character", "aria", (1, 2)),
    ("b", "wolf_1", "monster", "wolf", (6, 2)),
    ("b", "bandit_1", "monster", "bandit", (7, 2)),
]


class _NullPlanner:
    async def plan(self, brief: str) -> TurnPlan:
        raise NotImplementedError


def _persona(controller: NpcController) -> Persona:
    return controller._persona


def test_npc_controllers_use_monster_tactics(
    arena: Callable[..., tuple[GameState, list[Event]]], content: ContentDB
) -> None:
    state, _ = arena(ROWS, MEMBERS)
    controllers = npc_controllers(state, content, "b", _NullPlanner())
    assert set(controllers) == {"wolf_1", "bandit_1"}
    assert _persona(controllers["wolf_1"]) == Persona(
        name=state.creatures["wolf_1"].name, tactics=content.monsters["wolf"].tactics
    )
    assert _persona(controllers["bandit_1"]).tactics == content.monsters["bandit"].tactics


def test_npc_controllers_give_characters_a_name_only_persona(
    arena: Callable[..., tuple[GameState, list[Event]]], content: ContentDB
) -> None:
    state, _ = arena(ROWS, MEMBERS)
    controllers = npc_controllers(state, content, "a", _NullPlanner())
    assert {key: _persona(value) for key, value in controllers.items()} == {
        "aria": Persona(name=state.creatures["aria"].name)
    }


def test_npc_controllers_forward_options(
    arena: Callable[..., tuple[GameState, list[Event]]], content: ContentDB
) -> None:
    state, _ = arena(ROWS, MEMBERS)

    def narrate(actor_id: str, text: str) -> None:
        del actor_id, text

    controllers = npc_controllers(state, content, "b", _NullPlanner(), on_narration=narrate)
    assert all(controller._on_narration is narrate for controller in controllers.values())
