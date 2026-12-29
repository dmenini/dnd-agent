"""The engine's single entry point."""

from dnd.content import ActionCost, SpellDef, TurnUntil
from dnd.engine.choices import (
    AimChoice,
    AimOption,
    AttackChoice,
    AttackOption,
    CastChoice,
    Choice,
    IllegalChoice,
    MoveChoice,
    MoveOption,
    OpportunityAttackChoice,
    OpportunityAttackOption,
    PendingChoice,
    SimpleChoice,
    SimpleOption,
    SummonAttackChoice,
    SummonAttackOption,
    SummonMoveChoice,
    SummonMoveOption,
    UseChoice,
    UseOption,
)
from dnd.engine.combat import apply_effects, resolve_attack
from dnd.engine.durations import add_condition, instance_for, remove_conditions
from dnd.engine.events import ActionTaken, Event, ResourceSpent
from dnd.engine.movement import continue_move, preview_move, walk
from dnd.engine.options import turn_options
from dnd.engine.profiles import AttackProfile, attack_profiles
from dnd.engine.sightings import update_sightings
from dnd.engine.spells import aim_option, check_aim, is_offered, needs_aim, resolve_aim, resolve_cast
from dnd.engine.state import CastInProgress, Creature, GameState, TurnBudget
from dnd.engine.stats import speed_ft
from dnd.engine.stealth import find_hidden, hide, reveal
from dnd.engine.turns import check_encounter_end, end_turn


def apply(state: GameState, choice: Choice) -> tuple[GameState, list[Event]]:
    """Apply a choice to a copy of the state. The input state is never touched."""
    if state.outcome is not None:
        msg = "encounter is over"
        raise IllegalChoice(msg)
    working = state.model_copy(deep=True)
    pending = working.pending
    if pending is None:
        msg = "No choice is pending"
        raise IllegalChoice(msg)
    _validate(working, pending, choice)
    working.history.append(choice)
    events: list[Event] = []
    _dispatch(working, pending, choice, events)
    update_sightings(working)
    return working, events


def _validate(state: GameState, pending: PendingChoice, choice: Choice) -> None:  # noqa: C901
    match choice:
        case MoveChoice():
            if not any(isinstance(option, MoveOption) for option in pending.options):
                msg = "Move is not available"
                raise IllegalChoice(msg)
            preview_move(state, pending.actor, choice.to, choice.via)
        case SimpleChoice():
            matched = any(
                isinstance(o, SimpleOption) and o.type == choice.type and (o.cost == "bonus_action") == choice.bonus
                for o in pending.options
            )
        case AttackChoice():
            matched = any(
                isinstance(o, AttackOption)
                and o.attack == choice.attack
                and choice.target in o.targets
                and o.cost == ("bonus_action" if choice.bonus else "action")
                and (o.reckless or not choice.reckless)
                for o in pending.options
            )
        case UseChoice():
            matched = any(
                isinstance(o, UseOption) and o.action == choice.action and choice.target in o.targets
                for o in pending.options
            )
        case CastChoice():
            matched = is_offered(pending.options, pending.actor, choice)
        case AimChoice():
            matched = _aim_offered(state, pending, choice)
        case OpportunityAttackChoice():
            matched = any(
                isinstance(o, OpportunityAttackOption) and o.attack == choice.attack and o.target == choice.target
                for o in pending.options
            )
        case SummonMoveChoice() | SummonAttackChoice():
            matched = _summon_offered(state, pending, choice)
    if not isinstance(choice, MoveChoice) and not matched:
        msg = f"Choice {choice} is not among the pending options"
        raise IllegalChoice(msg)


def _summon_offered(state: GameState, pending: PendingChoice, choice: SummonMoveChoice | SummonAttackChoice) -> bool:
    """Whether the owner was offered this command; raises `IllegalChoice` for a path the summon cannot walk."""
    if isinstance(choice, SummonAttackChoice):
        return any(
            isinstance(option, SummonAttackOption)
            and option.summon == choice.summon
            and option.attack == choice.attack
            and choice.target in option.targets
            for option in pending.options
        )
    if not any(isinstance(option, SummonMoveOption) and option.summon == choice.summon for option in pending.options):
        return False
    preview_move(state, choice.summon, choice.to, choice.via)
    return True


def _aim_offered(state: GameState, pending: PendingChoice, choice: AimChoice) -> bool:
    """False without an aim step; raises `IllegalChoice` for an aim or sculpt the aim step does not allow."""
    option = next((o for o in pending.options if isinstance(o, AimOption)), None)
    if option is None:
        return False
    check_aim(state, option, state.creatures[pending.actor], choice)
    return True


def _dispatch(state: GameState, pending: PendingChoice, choice: Choice, events: list[Event]) -> None:  # noqa: C901, PLR0912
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
        case SimpleChoice(type="cancel"):
            state.cast_in_progress = None
        case SimpleChoice():
            _simple_action(state, actor, choice, events)
        case AttackChoice():
            _attack(state, actor, choice, events)
        case OpportunityAttackChoice():
            actor.budget.reaction_available = False
            resolve_attack(state, actor, state.creatures[choice.target], _profile(actor, choice.attack), events)
            _resume_move(state, events)
            return
        case UseChoice():
            _use(state, actor, choice, events)
        case CastChoice():
            if _cast(state, actor, choice, events):
                return
        case AimChoice():
            _aim(state, actor, choice, events)
        case SummonMoveChoice() | SummonAttackChoice():
            if _command(state, actor, choice, events):
                return
    _offer_turn(state, events)


def _command(
    state: GameState, owner: Creature, choice: SummonMoveChoice | SummonAttackChoice, events: list[Event]
) -> bool:
    """Move or attack with a commanded summon, as the summon. Return True if the move stopped to offer a reaction.

    The first command of a turn spends the owner's bonus action; later ones are free.
    """
    if not owner.budget.summon_commanded:
        owner.budget.bonus_actions -= 1
        owner.budget.summon_commanded = True
    summon = state.creatures[choice.summon]
    if isinstance(choice, SummonAttackChoice):
        _attack(state, summon, AttackChoice(attack=choice.attack, target=choice.target), events)
        return False
    preview = preview_move(state, summon.id, choice.to, choice.via)
    return walk(state, summon.id, preview.path, events)


def _attack(state: GameState, actor: Creature, choice: AttackChoice, events: list[Event]) -> None:
    """Spend the action or bonus action and resolve the attack."""
    if choice.bonus:
        actor.budget.bonus_actions -= 1
    else:
        actor.budget.actions -= 1
    actor.budget.attacks_made += 1
    if choice.reckless and actor.reckless_condition is not None:
        instance = instance_for(
            state,
            TurnUntil(type="turn", boundary="start", of="target"),
            condition=actor.reckless_condition,
            source=actor.reckless_condition,
            caster=actor,
            target=actor,
        )
        add_condition(state, actor, instance, events)
    resolve_attack(state, actor, state.creatures[choice.target], _profile(actor, choice.attack), events)


def _offer_turn(state: GameState, events: list[Event]) -> None:
    """Offer the current actor its turn options, unless the encounter is over or the actor is down."""
    find_hidden(state, events)
    if check_encounter_end(state, events):
        return
    actor = state.current_actor
    if not actor.is_conscious:
        state.move_in_progress = None
        state.cast_in_progress = None
        end_turn(state, events)
        return
    state.pending = PendingChoice(actor=actor.id, kind="turn", options=turn_options(state, actor))


def _profile(actor: Creature, attack_id: str) -> AttackProfile:
    return next(profile for profile in attack_profiles(actor) if profile.id == attack_id)


def _resume_move(state: GameState, events: list[Event]) -> None:
    """Continue the interrupted move after a reaction, unless the reaction ended the encounter or dropped the mover."""
    move = state.move_in_progress
    if move is None:
        msg = "No move in progress"
        raise IllegalChoice(msg)
    if check_encounter_end(state, events):
        return
    if state.creatures[move.actor].is_conscious:
        if continue_move(state, events):
            return
    else:
        state.move_in_progress = None
    _offer_turn(state, events)


def _use(state: GameState, actor: Creature, choice: UseChoice, events: list[Event]) -> None:
    action = next(action for action in actor.actions if action.id == choice.action)
    spend_cost(actor.budget, action.cost)
    if action.uses is not None:
        actor.resources[action.uses] -= 1
        events.append(ResourceSpent(actor=actor.id, resource=action.uses, remaining=actor.resources[action.uses]))
    if action.id in state.consumables:
        actor.items[action.id] -= 1
        if actor.items[action.id] == 0:
            del actor.items[action.id]
    events.append(ActionTaken(actor=actor.id, action=action.id))
    apply_effects(state, actor, state.creatures[choice.target], action.effects, action.id, events)


def spend_cost(budget: TurnBudget, cost: ActionCost) -> None:
    match cost:
        case "action":
            budget.actions -= 1
        case "bonus_action":
            budget.bonus_actions -= 1
        case "reaction":
            budget.reaction_available = False
        case "free":
            pass


def _cast(state: GameState, actor: Creature, choice: CastChoice, events: list[Event]) -> bool:
    """Cast a spell. Return True if it waits for an aim: area and cell spells spend nothing until aimed."""
    spell = next(spell for spell in actor.spells if spell.id == choice.spell)
    if needs_aim(spell):
        state.cast_in_progress = CastInProgress(actor=actor.id, spell=spell.id, slot=choice.slot)
        state.pending = PendingChoice(
            actor=actor.id,
            kind="aim",
            options=[
                aim_option(state, actor, spell, choice.slot),
                SimpleOption(type="cancel", label="Cancel", cost="free"),
            ],
        )
        return True
    _spend_spell_cost(actor, spell)
    resolve_cast(state, actor, choice, events)
    reveal(state, actor, events)
    return False


def _aim(state: GameState, actor: Creature, choice: AimChoice, events: list[Event]) -> None:
    cast = state.cast_in_progress
    if cast is None:
        msg = "No cast in progress"
        raise IllegalChoice(msg)
    state.cast_in_progress = None
    spell = next(spell for spell in actor.spells if spell.id == cast.spell)
    _spend_spell_cost(actor, spell)
    resolve_aim(state, actor, spell, cast.slot, choice, events)
    reveal(state, actor, events)


def _spend_spell_cost(actor: Creature, spell: SpellDef) -> None:
    spend_cost(actor.budget, spell.cost)
    if spell.cost == "bonus_action":
        actor.budget.cast_bonus_action_spell = True
    if spell.cost == "action" and spell.level > 0:
        actor.budget.cast_leveled_action_spell = True


def _spend_action(budget: TurnBudget, choice: SimpleChoice) -> None:
    if choice.bonus:
        budget.bonus_actions -= 1
    else:
        budget.actions -= 1


def _simple_action(state: GameState, actor: Creature, choice: SimpleChoice, events: list[Event]) -> None:
    budget = actor.budget
    events.append(ActionTaken(actor=actor.id, action=choice.type))
    match choice.type:
        case "dash":
            _spend_action(budget, choice)
            budget.movement_left_ft += speed_ft(state, actor)
        case "disengage":
            _spend_action(budget, choice)
            budget.disengaged = True
        case "dodge":
            budget.actions -= 1
            dodging = instance_for(
                state,
                TurnUntil(type="turn", boundary="start", of="caster"),
                condition="dodging",
                source=actor.id,
                caster=actor,
                target=actor,
            )
            add_condition(state, actor, dodging, events)
        case "hide":
            _spend_action(budget, choice)
            hide(state, actor, events)
        case "stand_up":
            budget.movement_left_ft -= speed_ft(state, actor) // 2
            remove_conditions(state, actor, lambda active: active.condition != "prone", events)
        case _:
            msg = f"Choice {choice.type} is not supported yet"
            raise IllegalChoice(msg)
