"""Create the creatures that a summon spell calls."""

import re

from dnd.content import Cell, MemberDef, SpellDef, SummonEffect
from dnd.engine.abilities import variables_for
from dnd.engine.durations import SUMMONED, add_condition, instance_for, remove_conditions
from dnd.engine.events import Event, SummonAppeared, SummonEnded, SummonEndReason
from dnd.engine.expressions import evaluate, fill_variables
from dnd.engine.geometry import FEET_PER_SQUARE, reachable_cells
from dnd.engine.monsters import build_monster
from dnd.engine.state import Creature, GameState, SummonInfo, TurnBudget
from dnd.engine.stats import speed_ft


def vanish(state: GameState, summon: Creature, reason: SummonEndReason, events: list[Event]) -> None:
    """Remove a summon from play: it is gone and dead, its marker is cleared and `SummonEnded` is reported.

    It also loses every concentration-linked instance it bears, so a caster with no target left loses concentration.
    It stays in `creatures` and `turn_order`, so ids that refer to it (a condition it applied) still resolve.
    """
    if summon.gone:
        return
    summon.gone = True
    summon.dead = True
    events.append(SummonEnded(summon=summon.id, name=summon.name, reason=reason))
    remove_conditions(state, summon, lambda active: not (active.condition == SUMMONED or active.concentration), events)


def insert_after(state: GameState, owner_id: str, new_id: str) -> None:
    """Put `new_id` in the turn order right after `owner_id`. The current actor stays the same creature."""
    index = state.turn_order.index(owner_id) + 1
    state.turn_order.insert(index, new_id)
    if index <= state.turn_index:
        state.turn_index += 1


def summon_creatures(
    state: GameState,
    caster: Creature,
    spell: SpellDef,
    effect: SummonEffect,
    at: Cell,
    events: list[Event],
) -> list[Creature]:
    """Create the summons of one cast on the nearest free cells to `at`, report them and return them in order.

    Each creature gets an id of the form `owner.spell.counter`. The counter never goes back, so an id is never reused.
    """
    definition = state.summon_defs[effect.monster]
    variables = variables_for(caster, spell_level=spell.level)
    attack_bonus = None if effect.attack_bonus is None else evaluate(effect.attack_bonus, variables, state.dice).total
    damage = None if effect.damage is None else fill_variables(effect.damage, variables)
    cells = _free_cells(state, at, effect.count)
    names = _names(state, definition.name, effect.count)
    created: list[Creature] = []
    anchor = caster.id
    for cell, name in zip(cells, names, strict=False):
        state.summon_counter += 1
        summon_id = f"{caster.id}.{spell.id}.{state.summon_counter}"
        creature = build_monster(
            definition, MemberDef(id=summon_id, kind="monster", ref=definition.id, at=cell), caster.party
        )
        attacks = [
            attack.model_copy(
                update={
                    "to_hit": attack.to_hit if attack_bonus is None else attack_bonus,
                    "damage": attack.damage if damage is None else damage,
                }
            )
            for attack in creature.attacks
        ]
        creature = creature.model_copy(
            update={
                "name": name,
                "attacks": attacks,
                "summon": SummonInfo(
                    owner=caster.id,
                    control=effect.control,
                    targetable=effect.targetable,
                    sees=effect.sees,
                    blocks=effect.blocks,
                ),
            }
        )
        state.creatures[summon_id] = creature
        if effect.control == "own_turn":
            insert_after(state, anchor, summon_id)
            anchor = summon_id
        else:  # a commanded summon can be commanded at once; its budget resets on its owner's turns
            creature.budget = TurnBudget(movement_left_ft=speed_ft(state, creature))
            if spell.cost == "bonus_action":  # the cast spent the bonus action; it counts as this turn's command
                caster.budget.summon_commanded = True
        marker = instance_for(state, effect.until, condition=SUMMONED, source=spell.id, caster=caster, target=creature)
        add_condition(state, creature, marker.model_copy(update={"concentration": spell.concentration}), events)
        events.append(SummonAppeared(owner=caster.id, summon=summon_id, name=name, spell=spell.id, cell=cell))
        created.append(creature)
    return created


def _free_cells(state: GameState, at: Cell, count: int) -> list[Cell]:
    """The `count` free floor cells nearest to `at` by walking (walls in the way count): by feet, then row, column."""
    occupied = {creature.position for creature in state.creatures.values() if creature.is_alive}
    grid = state.grid
    budget_ft = grid.width * grid.height * FEET_PER_SQUARE
    feet = {at: 0, **reachable_cells(grid, at, budget_ft, lambda _from, _to: (0, FEET_PER_SQUARE))}
    free = [cell for cell in feet if grid.is_floor(cell) and cell not in occupied]
    free.sort(key=lambda cell: (feet[cell], cell[1], cell[0]))
    return free[:count]


def _names(state: GameState, base: str, count: int) -> list[str]:
    """Display names for new summons. A name shared with a living creature is numbered from the lowest free number."""
    taken: set[int] = set()
    for creature in state.creatures.values():
        if creature.dead:  # a vanished summon is dead too
            continue
        if creature.name == base:
            taken.add(1)
        elif (match := re.fullmatch(rf"{re.escape(base)} (\d+)", creature.name)) is not None:
            taken.add(int(match[1]))
    if not taken and count == 1:
        return [base]
    names: list[str] = []
    number = 0
    while len(names) < count:
        number += 1
        if number not in taken:
            names.append(f"{base} {number}")
    return names
