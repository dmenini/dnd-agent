"""The options available to an actor during its turn."""

from dnd.engine.choices import MoveOption, Option, SimpleOption
from dnd.engine.movement import reachable_for
from dnd.engine.predicates import is_incapacitated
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
        options.extend(
            [
                SimpleOption(type="dash", label="Dash"),
                SimpleOption(type="disengage", label="Disengage"),
                SimpleOption(type="dodge", label="Dodge"),
            ]
        )
    stand_up_cost = speed_ft(state, actor) // 2
    if any(c.condition == "prone" for c in actor.conditions) and actor.budget.movement_left_ft >= stand_up_cost:
        options.append(SimpleOption(type="stand_up", label=f"Stand up ({stand_up_cost} ft)"))
    options.append(END_TURN)
    return options
