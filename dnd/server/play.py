"""Headless dev runner: heroes on BasicPolicy against raiders planned by a live LLM on Bedrock.

Run `uv run python -m dnd.server.play 7 --brief` to play seed 7 and print each brief sent to the LLM.
Use `--encounter wolf_pack` to play with the wizard, or `--encounter summoner_trial` for summons.
"""

import argparse
import asyncio
import logging
import time
from collections.abc import Awaitable, Callable

from dnd.agents import BasicPolicy, Controller, Planner, TurnPlan, describe_event
from dnd.agents.llm import NpcLlmSettings, StrandsPlanner
from dnd.agents.plan import AttackStep, CastStep, EndTurnStep, MoveStep, PlanStep, SimpleStep, UseStep
from dnd.agents.wiring import npc_controllers, summon_controller_factory
from dnd.content import ContentDB, default_content
from dnd.engine import new_game
from dnd.engine.events import Event, TurnStarted
from dnd.engine.state import Creature, GameState
from dnd.server.session import Step, run_session

DEFAULT_ENCOUNTER = "wolf_ambush"
HEROES = "heroes"
RAIDERS = "raiders"
DEFAULT_MAX_ROUNDS = 20


def _describe_step(step: PlanStep) -> str:
    match step:
        case MoveStep():
            return f"move {step.cell}"
        case AttackStep():
            return f"attack {step.target} with {step.attack}"
        case UseStep():
            return f"use {step.action} on {step.target}"
        case CastStep():
            return f"cast {step.spell} at {', '.join(step.targets) or step.focus or 'self'}"
        case SimpleStep():
            return f"simple {step.type}"
        case EndTurnStep():
            return "end turn"


class InspectingPlanner:
    """Wraps a planner and prints each plan (and optionally the brief) so a developer can inspect the LLM's choices."""

    def __init__(self, inner: Planner, out: Callable[[str], None] = print, *, show_brief: bool = False) -> None:
        self._inner = inner
        self._out = out
        self._show_brief = show_brief

    async def plan(self, brief: str) -> TurnPlan:
        if self._show_brief:
            self._out("--- brief ---")
            self._out(brief)
            self._out("--- end brief ---")
        started = time.perf_counter()
        try:
            plan = await self._inner.plan(brief)
        except Exception as exc:
            self._out(f"  planner failed: {exc!r}")
            raise
        seconds = time.perf_counter() - started
        for number, step in enumerate(plan.steps, start=1):
            self._out(f"  {number}. {_describe_step(step)}")
        self._out(f"  intent: {plan.intent}")
        self._out(f'  narration: "{plan.narration}"')
        self._out(f"  ({seconds:.1f} s)")
        return plan


def _narrate(_actor_id: str, text: str) -> None:
    print(f"  » {text}")


class _RoundCapReached(Exception):  # noqa: N818
    """Raised from the emitter to stop a session that runs past the round cap."""


def check_round_cap(event: Event, max_rounds: int) -> None:
    if isinstance(event, TurnStarted) and event.round > max_rounds:
        raise _RoundCapReached


def _make_emitter(names: dict[str, str], max_rounds: int) -> Callable[[Step], Awaitable[None]]:
    async def emit(step: Step) -> None:
        for event in step.events:
            check_round_cap(event, max_rounds)
            if isinstance(event, TurnStarted):
                print(f"== Round {event.round}: {names.get(event.actor, event.actor)}'s turn ==")
                continue
            line = describe_event(names, event)
            if line is not None:
                print(line)

    return emit


def summon_controllers(
    content: ContentDB, planner: Planner, current_state: Callable[[], GameState]
) -> Callable[[Creature], Controller]:
    """The `controller_for` of the run: a hero summon plays `BasicPolicy`, a raider summon is planned by the LLM."""

    def npc_for(creature: Creature) -> Controller:
        npcs = npc_controllers(current_state(), content, creature.party, planner, on_narration=_narrate)
        return npcs[creature.id]

    return summon_controller_factory(human=BasicPolicy(), hero_party=HEROES, npc_for=npc_for)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("seed", nargs="?", type=int, default=1)
    parser.add_argument("--brief", action="store_true", help="print each brief sent to the LLM")
    parser.add_argument("--encounter", default=DEFAULT_ENCOUNTER, help="encounter id from the content data")
    parser.add_argument("--max-rounds", type=int, default=DEFAULT_MAX_ROUNDS, help="stop after this many rounds")
    return parser.parse_args(argv)


async def main() -> None:
    args = parse_args()
    logging.basicConfig(level=logging.INFO)
    content = default_content()
    state, events = new_game(content, args.encounter, args.seed)
    names = {creature.id: creature.name for creature in state.creatures.values()} | dict(state.parties)
    planner = InspectingPlanner(StrandsPlanner(NpcLlmSettings()), show_brief=args.brief)
    controllers: dict[str, Controller] = {
        creature.id: BasicPolicy() for creature in state.creatures.values() if creature.party == HEROES
    }
    controllers.update(npc_controllers(state, content, RAIDERS, planner, on_narration=_narrate))
    printer = _make_emitter(names, args.max_rounds)
    latest = [state]

    async def emit(step: Step) -> None:
        latest[0] = step.after
        names.update({creature.id: creature.name for creature in step.after.creatures.values()})  # new summons
        await printer(step)

    controller_for = summon_controllers(content, planner, lambda: latest[0])
    try:
        final = await run_session(state, controllers, emit, initial_events=events, controller_for=controller_for)
    except _RoundCapReached:
        print(f"stopped: round cap {args.max_rounds} reached (no winner)")
        return
    print(f"outcome: {final.outcome}")


if __name__ == "__main__":
    asyncio.run(main())
