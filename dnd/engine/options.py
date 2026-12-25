"""The options available to an actor during its turn."""

from dnd.engine.choices import AttackOption, MoveOption, Option, SimpleOption
from dnd.engine.geometry import distance_ft, line_of_sight
from dnd.engine.movement import reachable_for
from dnd.engine.predicates import condition_ids, is_incapacitated
from dnd.engine.profiles import AttackProfile, attack_profiles
from dnd.engine.state import Creature, GameState
from dnd.engine.stats import speed_ft

END_TURN = SimpleOption(type="end_turn", label="End turn")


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
            )
        )
    if actor.budget.actions >= 1:
        options.extend(attack_options(state, actor))
        options.extend(
            [
                SimpleOption(type="dash", label="Dash"),
                SimpleOption(type="disengage", label="Disengage"),
                SimpleOption(type="dodge", label="Dodge"),
            ]
        )
    stand_up_cost = speed_ft(state, actor) // 2
    if "prone" in condition_ids(state, actor) and actor.budget.movement_left_ft >= stand_up_cost:
        options.append(SimpleOption(type="stand_up", label=f"Stand up ({stand_up_cost} ft)"))
    options.append(END_TURN)
    return options


def attack_options(state: GameState, actor: Creature) -> list[AttackOption]:
    """One option per attack profile with at least one valid target, targets in creature order."""
    options = []
    for profile in attack_profiles(actor):
        targets = [
            target.id
            for target in state.creatures.values()
            if target.is_alive and target.party != actor.party and _in_range(state, actor, target, profile)
        ]
        if targets:
            options.append(AttackOption(label=f"Attack with {profile.name}", attack=profile.id, targets=targets))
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
