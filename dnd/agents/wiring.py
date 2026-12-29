"""Builds one NPC controller per creature of a party."""

from collections.abc import Callable
from typing import TypedDict, Unpack

from dnd.agents.base import Controller
from dnd.agents.brief import Persona
from dnd.agents.npc import NpcController
from dnd.agents.plan import Planner, PlanReport
from dnd.content import ContentDB
from dnd.engine.state import Creature, GameState


def _persona(creature: Creature, content: ContentDB) -> Persona:
    """A monster (a summon too) speaks with its name and the tactics of its stat block."""
    if creature.kind == "monster":
        monster = content.monsters[creature.ref]
        return Persona(name=creature.name, tactics=monster.tactics)
    return Persona(name=creature.name)


class ControllerOptions(TypedDict, total=False):
    """Keyword options passed to every `NpcController`."""

    fallback: Controller | None
    memory_rounds: int
    plan_timeout_s: float
    on_narration: Callable[[str, str], None] | None
    on_plan: Callable[[str, PlanReport], None] | None


def npc_controllers(
    state: GameState, content: ContentDB, party: str, planner: Planner, **controller_options: Unpack[ControllerOptions]
) -> dict[str, NpcController]:
    """One controller per creature of `party`. `state` is read here only and never reaches a controller."""
    return {
        creature.id: NpcController(creature.id, _persona(creature, content), planner, **controller_options)
        for creature in state.creatures.values()
        if creature.party == party
    }


def summon_controller_factory(
    *, human: Controller, hero_party: str, npc_for: Callable[[GameState, Creature], Controller]
) -> Callable[[GameState, Creature], Controller]:
    """The `controller_for` of a session: a summon of the hero party uses `human`, any other gets `npc_for`'s."""

    def factory(state: GameState, creature: Creature) -> Controller:
        return human if creature.party == hero_party else npc_for(state, creature)

    return factory
