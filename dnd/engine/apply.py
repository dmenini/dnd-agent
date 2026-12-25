"""The engine's single entry point."""

from dnd.engine.choices import (
    AttackChoice,
    AttackOption,
    Choice,
    IllegalChoice,
    MoveChoice,
    MoveOption,
    OpportunityAttackChoice,
    OpportunityAttackOption,
    PendingChoice,
    SimpleChoice,
    SimpleOption,
    UseChoice,
    UseOption,
)
from dnd.engine.combat import resolve_attack
from dnd.engine.events import ActionTaken, ConditionAdded, ConditionRemoved, Event
from dnd.engine.movement import continue_move, preview_move, walk
from dnd.engine.options import turn_options
from dnd.engine.profiles import AttackProfile, attack_profiles
from dnd.engine.state import ActiveCondition, Creature, GameState
from dnd.engine.stats import speed_ft
from dnd.engine.turns import end_turn


def apply(state: GameState, choice: Choice) -> tuple[GameState, list[Event]]:
    """Apply a choice to a copy of the state. The input state is never touched."""
    working = state.model_copy(deep=True)
    pending = working.pending
    if pending is None:
        msg = "No choice is pending"
        raise IllegalChoice(msg)
    _validate(working, pending, choice)
    working.history.append(choice)
    events: list[Event] = []
    _dispatch(working, pending, choice, events)
    return working, events


def _validate(state: GameState, pending: PendingChoice, choice: Choice) -> None:
    match choice:
        case MoveChoice():
            if not any(isinstance(option, MoveOption) for option in pending.options):
                msg = "Move is not available"
                raise IllegalChoice(msg)
            preview_move(state, pending.actor, choice.to, choice.via)
        case SimpleChoice():
            matched = any(isinstance(o, SimpleOption) and o.type == choice.type for o in pending.options)
        case AttackChoice():
            matched = any(
                isinstance(o, AttackOption) and o.attack == choice.attack and choice.target in o.targets
                for o in pending.options
            )
        case UseChoice():
            matched = any(
                isinstance(o, UseOption) and o.action == choice.action and choice.target in o.targets
                for o in pending.options
            )
        case OpportunityAttackChoice():
            matched = any(
                isinstance(o, OpportunityAttackOption) and o.attack == choice.attack and o.target == choice.target
                for o in pending.options
            )
    if not isinstance(choice, MoveChoice) and not matched:
        msg = f"Choice {choice} is not among the pending options"
        raise IllegalChoice(msg)


def _dispatch(state: GameState, pending: PendingChoice, choice: Choice, events: list[Event]) -> None:
    actor = state.creatures[pending.actor]
    match choice:
        case MoveChoice():
            preview = preview_move(state, actor.id, choice.to, choice.via)
            if walk(state, actor.id, preview.path, events):
                return
        case SimpleChoice(type="end_turn"):
            end_turn(state, events)
            return
        case SimpleChoice(type="decline"):
            _resume_move(state, events)
            return
        case SimpleChoice():
            _simple_action(state, actor, choice, events)
        case AttackChoice():
            actor.budget.actions -= 1
            resolve_attack(state, actor, state.creatures[choice.target], _profile(actor, choice.attack), events)
        case OpportunityAttackChoice():
            actor.budget.reaction_available = False
            resolve_attack(state, actor, state.creatures[choice.target], _profile(actor, choice.attack), events)
            _resume_move(state, events)
            return
        case UseChoice():
            msg = f"Choice {choice.type} is not supported yet"
            raise IllegalChoice(msg)
    _offer_turn(state)


def _offer_turn(state: GameState) -> None:
    actor = state.current_actor
    state.pending = PendingChoice(actor=actor.id, kind="turn", options=turn_options(state, actor))


def _profile(actor: Creature, attack_id: str) -> AttackProfile:
    return next(profile for profile in attack_profiles(actor) if profile.id == attack_id)


def _resume_move(state: GameState, events: list[Event]) -> None:
    """Continue the interrupted move after a reaction, unless the reaction dropped the mover."""
    move = state.move_in_progress
    if move is None:
        msg = "No move in progress"
        raise IllegalChoice(msg)
    mover = state.creatures[move.actor]
    if mover.is_conscious:
        if continue_move(state, events):
            return
    else:
        state.move_in_progress = None
        if mover.dead and mover.id == state.current_actor.id:
            end_turn(state, events)
            return
    _offer_turn(state)


def _simple_action(state: GameState, actor: Creature, choice: SimpleChoice, events: list[Event]) -> None:
    budget = actor.budget
    match choice.type:
        case "dash":
            budget.actions -= 1
            budget.movement_left_ft += speed_ft(state, actor)
        case "disengage":
            budget.actions -= 1
            budget.disengaged = True
        case "dodge":
            budget.actions -= 1
            actor.conditions.append(ActiveCondition(condition="dodging", source=actor.id, expires="start_of_turn"))
        case "stand_up":
            budget.movement_left_ft -= speed_ft(state, actor) // 2
            actor.conditions = [c for c in actor.conditions if c.condition != "prone"]
        case _:
            msg = f"Choice {choice.type} is not supported yet"
            raise IllegalChoice(msg)
    events.append(ActionTaken(actor=actor.id, action=choice.type))
    if choice.type == "dodge":
        events.append(ConditionAdded(target=actor.id, condition="dodging"))
    elif choice.type == "stand_up":
        events.append(ConditionRemoved(target=actor.id, condition="prone"))
