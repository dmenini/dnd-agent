"""An NPC controller that plans each turn with a Planner, re-plans once, and falls back to a scripted policy."""

import asyncio
import logging
import time
from collections.abc import Callable

from pydantic import ValidationError

from dnd.agents.base import Controller
from dnd.agents.brief import Persona, render_brief
from dnd.agents.candidates import Candidate, best_aim, candidate_cells
from dnd.agents.memory import Memory
from dnd.agents.plan import (
    MAX_PLAN_STEPS,
    AttackStep,
    CastStep,
    EndTurnStep,
    MoveStep,
    Planner,
    PlannerError,
    PlanReport,
    PlanStep,
    SimpleStep,
    UseStep,
)
from dnd.agents.policy import BasicPolicy
from dnd.content import Cell
from dnd.engine.choices import (
    AimChoice,
    AimOption,
    AttackChoice,
    AttackOption,
    CastChoice,
    CastOption,
    Choice,
    MoveChoice,
    MoveOption,
    PendingChoice,
    SimpleChoice,
    SimpleOption,
    SummonAttackOption,
    SummonMoveOption,
    UseChoice,
    UseOption,
    pick_simple_option,
    simple_choice_for,
)
from dnd.engine.events import Event
from dnd.engine.spells import is_offered
from dnd.engine.view import PartyView

logger = logging.getLogger(__name__)

_END_TURN = SimpleChoice(type="end_turn")


def _visible_enemy_ids(view: PartyView, actor_id: str) -> set[str]:
    party = next(creature.party for creature in view.creatures if creature.id == actor_id)
    return {
        creature.id
        for creature in view.creatures
        if creature.party != party and not creature.dead and creature.health != "down"
    }


def _cast_slot(step: CastStep, pending: PendingChoice) -> int | None:
    """The step's slot, or None for an offered cantrip: a cantrip spends no slot, whatever slot the plan names."""
    cantrip = any(
        isinstance(option, CastOption) and option.spell == step.spell and option.level == 0
        for option in pending.options
    )
    return None if cantrip else step.slot


def _opens_aim(step: CastStep, pending: PendingChoice) -> bool:
    """True when the step's spell is offered with an area or cell target, so an aim step follows."""
    return any(
        isinstance(option, CastOption) and option.spell == step.spell and option.target in ("area", "cell")
        for option in pending.options
    )


def _position(view: PartyView, actor_id: str) -> Cell:
    return next(creature.position for creature in view.creatures if creature.id == actor_id)


def _only_end_turn(pending: PendingChoice) -> bool:
    return all(isinstance(option, SimpleOption) and option.type == "end_turn" for option in pending.options)


def _match_move(step: MoveStep, pending: PendingChoice, candidates: dict[str, Candidate]) -> Choice | None:
    candidate = candidates.get(step.cell)
    move = next((option for option in pending.options if isinstance(option, MoveOption)), None)
    if candidate is None or move is None or f"{candidate.cell[0]},{candidate.cell[1]}" not in move.reachable:
        return None
    return MoveChoice(to=candidate.cell)


def _match_attack(step: AttackStep, pending: PendingChoice) -> Choice | None:
    option = next(
        (
            option
            for option in pending.options
            if isinstance(option, AttackOption) and option.attack == step.attack and step.target in option.targets
        ),
        None,
    )
    if option is None:
        return None
    return AttackChoice(
        attack=step.attack,
        target=step.target,
        bonus=option.cost == "bonus_action",
        reckless=step.reckless and option.reckless,
    )


def _match_simple(step: SimpleStep, pending: PendingChoice) -> Choice | None:
    """The offered option for a simple step, by the step's bonus flag."""
    offered = [option for option in pending.options if isinstance(option, SimpleOption)]
    chosen = pick_simple_option(offered, step.type, bonus=step.bonus)
    if chosen is None:
        return None
    return simple_choice_for(chosen)


def _match(step: PlanStep, pending: PendingChoice, candidates: dict[str, Candidate]) -> Choice | None:
    """The legal choice for a plan step, or None if the pending options do not allow it."""
    match step:
        case MoveStep():
            return _match_move(step, pending, candidates)
        case AttackStep():
            return _match_attack(step, pending)
        case UseStep():
            offered = any(
                isinstance(option, UseOption) and option.action == step.action and step.target in option.targets
                for option in pending.options
            )
            return UseChoice(action=step.action, target=step.target) if offered else None
        case CastStep():
            choice = CastChoice(
                spell=step.spell, slot=_cast_slot(step, pending), targets=step.targets, condition=step.condition
            )
            return choice if is_offered(pending.options, pending.actor, choice) else None
        case SimpleStep():
            return _match_simple(step, pending)
        case EndTurnStep():
            return _END_TURN


class NpcController:
    """Asks the planner once per turn, maps plan steps to legal choices, and never stalls on a bad plan."""

    def __init__(
        self,
        actor_id: str,
        persona: Persona,
        planner: Planner,
        *,
        fallback: Controller | None = None,
        memory_rounds: int = 2,
        plan_timeout_s: float = 20.0,
        on_narration: Callable[[str, str], None] | None = None,
        on_plan: Callable[[str, PlanReport], None] | None = None,
    ) -> None:
        self._actor_id = actor_id
        self._persona = persona
        self._planner = planner
        self._fallback: Controller = fallback if fallback is not None else BasicPolicy()
        self._memory = Memory(rounds=memory_rounds)
        self._plan_timeout_s = plan_timeout_s
        self._on_narration = on_narration
        self._on_plan = on_plan
        self._round: int | None = None
        self._steps: list[PlanStep] = []
        self._next_step = 0
        self._candidates: dict[str, Candidate] = {}
        self._enemies_at_plan: set[str] = set()
        self._moved_from: Cell | None = None
        self._replanned = False
        self._falling_back = False
        self._casting: CastStep | None = None

    def observe(self, view: PartyView, events: list[Event]) -> None:
        self._memory.record(view, events)

    async def choose(self, view: PartyView, pending: PendingChoice) -> Choice:
        if pending.kind == "reaction":
            return await self._fall_back(view, pending)
        if pending.kind == "aim":
            return await self._aim(view, pending)
        if _only_end_turn(pending):
            return _END_TURN  # nothing to plan, such as an incapacitated actor
        if view.round != self._round:
            self._start_turn(view.round)
            await self._plan(view, pending)
        moved_from, self._moved_from = self._moved_from, None
        while not self._falling_back:
            reason = self._replan_reason(view, moved_from)
            choice = None if reason is not None else self._next_choice(view, pending)
            if choice is _END_TURN and (command := await self._command_summons(view, pending)) is not None:
                return command
            if choice is not None:
                if isinstance(choice, MoveChoice):
                    self._moved_from = _position(view, self._actor_id)
                return choice
            reason = reason or "next step has no legal match"
            if self._replanned:
                logger.warning("%s falls back for the rest of the turn: %s", self._actor_id, reason)
                self._falling_back = True
            else:
                logger.info("%s re-plans: %s", self._actor_id, reason)
                self._replanned = True
                moved_from = None
                await self._plan(view, pending)
        return await self._fall_back(view, pending)

    async def _command_summons(self, view: PartyView, pending: PendingChoice) -> Choice | None:
        """After the plan, let the fallback policy command summons. It sees only the summon options and end_turn."""
        options = [option for option in pending.options if isinstance(option, SummonAttackOption | SummonMoveOption)]
        if not options:
            return None
        end_turn = [
            option for option in pending.options if isinstance(option, SimpleOption) and option.type == "end_turn"
        ]
        choice = await self._fallback.choose(view, pending.model_copy(update={"options": [*options, *end_turn]}))
        return None if choice == _END_TURN else choice

    async def _aim(self, view: PartyView, pending: PendingChoice) -> Choice:
        """Answer an aim step from the cast step that opened it. No LLM call."""
        step, self._casting = self._casting, None
        if step is None:
            return await self._fall_back(view, pending)
        option = next(option for option in pending.options if isinstance(option, AimOption))
        cancel = SimpleChoice(type="cancel")
        if not option.template and not option.cells:  # a cell spell such as Misty Step: focus is a candidate id
            candidate = self._candidates.get(step.focus or "")
            if candidate is None or f"{candidate.cell[0]},{candidate.cell[1]}" not in option.aims:
                return cancel
            return AimChoice(at=candidate.cell)
        best = best_aim(view, option, self._actor_id, step.focus)
        return cancel if best is None else AimChoice(at=best[0], sculpt=best[1])

    async def _fall_back(self, view: PartyView, pending: PendingChoice) -> Choice:
        self._casting = None
        return await self._fallback.choose(view, pending)

    def _start_turn(self, round_number: int) -> None:
        self._round = round_number
        self._steps = []
        self._next_step = 0
        self._candidates = {}
        self._moved_from = None
        self._replanned = False
        self._falling_back = False
        self._casting = None

    async def _plan(self, view: PartyView, pending: PendingChoice) -> None:
        candidates = candidate_cells(view, pending, self._actor_id)
        brief = render_brief(view, pending, self._actor_id, self._persona, candidates, self._memory.lines(view.round))
        started = time.monotonic()
        try:
            plan = await asyncio.wait_for(self._planner.plan(brief), self._plan_timeout_s)
        except (PlannerError, TimeoutError, ValidationError) as error:
            logger.warning("%s falls back for the rest of the turn: planner failed: %r", self._actor_id, error)
            self._falling_back = True
            return
        if self._on_plan is not None:
            self._on_plan(self._actor_id, PlanReport(plan=plan, latency_s=time.monotonic() - started))
        self._steps = plan.steps[:MAX_PLAN_STEPS]
        self._next_step = 0
        self._candidates = {candidate.id: candidate for candidate in candidates}
        self._enemies_at_plan = _visible_enemy_ids(view, self._actor_id)
        self._memory.note_plan(view.round, plan.intent, plan.narration)
        if plan.narration and self._on_narration is not None:
            self._on_narration(self._actor_id, plan.narration)

    def _replan_reason(self, view: PartyView, moved_from: Cell | None) -> str | None:
        if moved_from is not None and _position(view, self._actor_id) == moved_from:
            return "the last move made no progress"
        new_enemies = _visible_enemy_ids(view, self._actor_id) - self._enemies_at_plan
        if new_enemies:
            return f"new enemies in sight: {', '.join(sorted(new_enemies))}"
        return None

    def _next_choice(self, view: PartyView, pending: PendingChoice) -> Choice | None:
        position = _position(view, self._actor_id)
        while self._next_step < len(self._steps) and self._is_stay(self._steps[self._next_step], position):
            self._next_step += 1  # a move to the current cell is a no-op, not an illegal step
        if self._next_step >= len(self._steps):
            return _END_TURN
        choice = _match(self._steps[self._next_step], pending, self._candidates)
        if choice is not None:
            self._next_step += 1
            step = self._steps[self._next_step - 1]
            self._casting = step if isinstance(step, CastStep) and _opens_aim(step, pending) else None
        return choice

    def _is_stay(self, step: PlanStep, position: Cell) -> bool:
        if not isinstance(step, MoveStep):
            return False
        candidate = self._candidates.get(step.cell)
        return candidate is not None and candidate.cell == position
