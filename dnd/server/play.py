"""Headless dev runner: heroes on BasicPolicy against raiders planned by a live LLM on Bedrock."""

import asyncio
import logging
import sys

from dnd.agents import BasicPolicy, Controller
from dnd.agents.llm import NpcLlmSettings, StrandsPlanner
from dnd.agents.wiring import npc_controllers
from dnd.content import default_content
from dnd.engine import new_game
from dnd.engine.events import Event
from dnd.server.session import run_session

ENCOUNTER = "wolf_ambush"
HEROES = "heroes"
RAIDERS = "raiders"


def _describe(event: Event) -> str:
    parts: list[str] = [event.type]
    for field in ("actor", "target"):
        value = getattr(event, field, None)
        if value is not None:
            parts.append(f"{field}={value}")
    return " ".join(parts)


async def _emit(events: list[Event]) -> None:
    for event in events:
        print(_describe(event))


def _narrate(actor_id: str, text: str) -> None:
    print(f"{actor_id}: {text}")


async def main() -> None:
    logging.basicConfig(level=logging.INFO)
    seed = int(sys.argv[1]) if len(sys.argv) > 1 else 1
    content = default_content()
    state, events = new_game(content, ENCOUNTER, seed)
    planner = StrandsPlanner(NpcLlmSettings())
    controllers: dict[str, Controller] = {
        creature.id: BasicPolicy() for creature in state.creatures.values() if creature.party == HEROES
    }
    controllers.update(npc_controllers(state, content, RAIDERS, planner, on_narration=_narrate))
    final = await run_session(state, controllers, _emit, initial_events=events)
    print(f"outcome: {final.outcome}")


if __name__ == "__main__":
    asyncio.run(main())
