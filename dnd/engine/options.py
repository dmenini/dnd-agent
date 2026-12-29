"""The options available to an actor during its turn."""

from dnd.content import ActionDef, Cell
from dnd.engine.choices import (
    AttackMode,
    AttackOption,
    CellTactics,
    MoveOption,
    Option,
    OptionCost,
    SimpleOption,
    SummonAttackOption,
    SummonMoveOption,
    UseOption,
)
from dnd.engine.combat import ranged_penalties
from dnd.engine.events import Contribution
from dnd.engine.geometry import distance_ft, line_of_sight
from dnd.engine.modifiers import Query, query, roll_mode
from dnd.engine.movement import provokers_by_cell, reachable_for
from dnd.engine.predicates import (
    ADJACENT_FT,
    commanded_summons,
    condition_ids,
    evaluate_predicate,
    is_incapacitated,
    is_targetable,
)
from dnd.engine.profiles import AttackProfile, attack_profiles
from dnd.engine.spells import cast_options
from dnd.engine.state import Creature, GameState
from dnd.engine.stats import speed_ft
from dnd.engine.stealth import can_hide, is_hidden
from dnd.engine.visibility import knows

END_TURN = SimpleOption(type="end_turn", label="End turn", cost="free")


def turn_options(state: GameState, actor: Creature) -> list[Option]:
    if is_incapacitated(state, actor):
        return [END_TURN]
    options: list[Option] = []
    reachable = reachable_for(state, actor)
    if reachable:
        options.append(
            MoveOption(
                label=f"Move (up to {actor.budget.movement_left_ft} ft)",
                reachable={f"{x},{y}": feet for (x, y), feet in reachable.items()},
                tactics=_move_tactics(state, actor, list(reachable)),
            )
        )
    options.extend(attack_options(state, actor))
    if actor.budget.actions >= 1:
        options.extend(
            [
                SimpleOption(type="dash", label="Dash", cost="action"),
                SimpleOption(type="disengage", label="Disengage", cost="action"),
                SimpleOption(type="dodge", label="Dodge", cost="action"),
            ]
        )
        if can_hide(state, actor):
            options.append(SimpleOption(type="hide", label="Hide", cost="action"))
    if actor.budget.bonus_actions >= 1 and state.current_actor.id == actor.id:
        for action_id in actor.bonus_simple_actions:
            if action_id == "hide" and not can_hide(state, actor):
                continue
            label = f"{action_id.capitalize()} (bonus action)"
            options.append(SimpleOption(type=action_id, label=label, cost="bonus_action"))
    options.extend(use_options(state, actor))
    options.extend(cast_options(state, actor))
    options.extend(summon_options(state, actor))
    stand_up_cost = speed_ft(state, actor) // 2
    if "prone" in condition_ids(state, actor) and actor.budget.movement_left_ft >= stand_up_cost:
        options.append(SimpleOption(type="stand_up", label=f"Stand up ({stand_up_cost} ft)", cost="movement"))
    options.append(END_TURN)
    return options


def summon_options(state: GameState, owner: Creature) -> list[SummonMoveOption | SummonAttackOption]:
    """Move and attack options of the owner's commanded summons; `owner` must be the current actor.

    The first command of a turn costs the owner's bonus action; later commands that turn are free.
    """
    if owner.budget.summon_commanded:
        cost: OptionCost = "free"
    elif owner.budget.bonus_actions >= 1:
        cost = "bonus_action"
    else:
        return []
    options: list[SummonMoveOption | SummonAttackOption] = []
    for summon in commanded_summons(state, owner):
        if is_incapacitated(state, summon):
            continue
        reachable = reachable_for(state, summon)
        if reachable:
            options.append(
                SummonMoveOption(
                    label=f"Move {summon.name} (up to {summon.budget.movement_left_ft} ft)",
                    summon=summon.id,
                    cost=cost,
                    reachable={f"{x},{y}": feet for (x, y), feet in reachable.items()},
                    tactics=_move_tactics(state, summon, list(reachable)),
                )
            )
        options.extend(
            SummonAttackOption(
                label=f"{summon.name}: {option.label}",
                summon=summon.id,
                cost=cost,
                attack=option.attack,
                targets=option.targets,
                modes=option.modes,
            )
            for option in attack_options(state, summon)
        )
    return options


def _move_tactics(state: GameState, actor: Creature, cells: list[Cell]) -> dict[str, CellTactics]:
    """Per reachable and current cell: enemies that get an opportunity attack, attacks that roll with (dis)advantage."""
    provokers = provokers_by_cell(state, actor, cells)
    profiles = attack_profiles(actor) if actor.budget.actions >= 1 else []
    targets = _known_hostiles(state, actor)
    scratch = state.model_copy(deep=True) if profiles and targets else None
    tactics: dict[str, CellTactics] = {}
    for cell in [actor.position, *cells]:
        modes = [] if scratch is None else _attack_modes(scratch, actor.id, cell, [t.id for t in targets], profiles)
        entry = CellTactics(provokes=provokers.get(cell, []), attack_modes=modes)
        if entry.provokes or entry.attack_modes:
            tactics[f"{cell[0]},{cell[1]}"] = entry
    return tactics


def _known_hostiles(state: GameState, actor: Creature) -> list[Creature]:
    return [
        target
        for target in state.creatures.values()
        if target.is_alive
        and is_targetable(target)
        and target.party != actor.party
        and knows(state, actor.party, target)
    ]


def _attack_modes(
    scratch: GameState, actor_id: str, cell: Cell, target_ids: list[str], profiles: list[AttackProfile]
) -> list[AttackMode]:
    """Roll modes of each attack against each target in range, with the actor moved to `cell` in `scratch`.

    Matches `resolve_attack`, but only the known `target_ids` count as adjacent hostiles, so fog is kept.
    """
    actor = scratch.creatures[actor_id]
    origin = actor.position
    actor.position = cell
    try:
        modes = []
        for profile in profiles:
            for target_id in target_ids:
                if not _in_range(scratch, actor, scratch.creatures[target_id], profile):
                    continue
                target = scratch.creatures[target_id]
                result = query(
                    scratch,
                    Query(kind="attack_roll", actor=actor_id, target=target_id, attack=profile, adds="none"),
                )
                penalties = [
                    Contribution(source=source, kind="disadvantage")
                    for source in ranged_penalties(scratch, actor, target, profile, hostile_ids=target_ids)
                ]
                mode = roll_mode([*result.contributions, *penalties])
                if mode != "normal":
                    modes.append(AttackMode(attack=profile.id, target=target_id, mode=mode))
        return modes
    finally:
        actor.position = origin


def attack_options(state: GameState, actor: Creature) -> list[AttackOption]:
    """One option per attack profile with at least one valid target, targets in creature order.

    A bearer of a `bonus_attack` condition with a bonus action left also gets one bonus option per melee weapon profile.
    """
    options: list[AttackOption] = []
    can_attack = actor.budget.actions >= 1
    can_bonus = (
        actor.budget.bonus_actions >= 1
        and state.current_actor.id == actor.id
        and any(
            state.conditions[condition].bonus_attack == "melee_weapon"
            for condition in condition_ids(state, actor)
            if condition in state.conditions
        )
    )
    if not (can_attack or can_bonus):
        return options
    can_reckless = (
        actor.reckless_condition is not None and state.current_actor.id == actor.id and actor.budget.attacks_made == 0
    )
    scratch: GameState | None = None
    known_ids = [target.id for target in _known_hostiles(state, actor)]
    for profile in attack_profiles(actor):
        targets = [
            target.id
            for target in state.creatures.values()
            if target.is_alive
            and is_targetable(target)
            and target.party != actor.party
            and not is_hidden(target)
            and _in_range(state, actor, target, profile)
        ]
        if not targets:
            continue
        if scratch is None:
            scratch = state.model_copy(deep=True)
        modes = {
            mode.target: mode.mode
            for mode in _attack_modes(scratch, actor.id, actor.position, known_ids, [profile])
            if mode.target in targets
        }
        reckless = can_reckless and profile.kind == "melee" and profile.ability == "str"
        if can_attack:
            options.append(
                AttackOption(
                    label=f"Attack with {profile.name}",
                    attack=profile.id,
                    targets=targets,
                    modes=modes,
                    reckless=reckless,
                )
            )
        if can_bonus and profile.kind == "melee" and profile.source == "weapon":
            options.append(
                AttackOption(
                    label=f"Bonus attack with {profile.name}",
                    cost="bonus_action",
                    attack=profile.id,
                    targets=targets,
                    modes=modes,
                    reckless=reckless,  # Reckless Attack: the first attack of the turn, also a Frenzy bonus attack
                )
            )
    return options


def _in_range(state: GameState, attacker: Creature, target: Creature, profile: AttackProfile) -> bool:
    distance = distance_ft(attacker.position, target.position)
    if profile.kind == "melee":
        return distance <= profile.reach_ft
    return (
        profile.long_range_ft is not None
        and distance <= profile.long_range_ft
        and line_of_sight(state.grid, attacker.position, target.position)
    )


def use_options(state: GameState, actor: Creature) -> list[UseOption]:
    """One option per action or consumable the actor can afford, with its targets."""
    return [
        UseOption(label=action.name, cost=action.cost, action=action.id, targets=_use_targets(state, actor, action))
        for action in actor.actions
        if can_use(state, actor, action)
    ]


def can_use(state: GameState, actor: Creature, action: ActionDef) -> bool:
    budget = actor.budget
    has_cost = {
        "action": budget.actions >= 1,
        "bonus_action": budget.bonus_actions >= 1,
        "reaction": budget.reaction_available,
        "free": True,
    }[action.cost]
    has_resource = action.uses is None or actor.resources.get(action.uses, 0) >= 1
    has_item = action.id not in state.consumables or actor.items.get(action.id, 0) >= 1
    allowed = action.when is None or evaluate_predicate(state, action.when, actor, None, None)
    return has_cost and has_resource and has_item and allowed


def _use_targets(state: GameState, actor: Creature, action: ActionDef) -> list[str]:
    if action.target == "self":
        return [actor.id]
    return [
        actor.id,
        *(
            other.id
            for other in state.creatures.values()
            if other.id != actor.id and other.is_alive and distance_ft(actor.position, other.position) <= ADJACENT_FT
        ),
    ]
