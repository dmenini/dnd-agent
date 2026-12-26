"""Builds one NPC controller per creature of a party."""

from typing import Any

from dnd.agents.brief import Persona
from dnd.agents.npc import NpcController
from dnd.agents.plan import Planner
from dnd.content import ContentDB
from dnd.engine.state import Creature, GameState


def _persona(creature: Creature, content: ContentDB) -> Persona:
    if creature.kind == "monster":
        monster = content.monsters[creature.ref]
        return Persona(name=monster.name, tactics=monster.tactics)
    return Persona(name=creature.name)


def npc_controllers(
    state: GameState, content: ContentDB, party: str, planner: Planner, **controller_options: Any
) -> dict[str, NpcController]:
    """One controller per creature of `party`. `state` is read here only and never reaches a controller."""
    return {
        creature.id: NpcController(creature.id, _persona(creature, content), planner, **controller_options)
        for creature in state.creatures.values()
        if creature.party == party
    }
