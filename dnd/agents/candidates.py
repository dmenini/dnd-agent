"""Candidate destination cells for an LLM-controlled NPC, labeled P0, P1, … with tactical tags."""

from typing import Final

from pydantic import BaseModel, ConfigDict

from dnd.content import Cell
from dnd.engine.choices import MoveOption, PendingChoice
from dnd.engine.geometry import GridMap, distance_ft, line_of_sight
from dnd.engine.profiles import AttackProfile
from dnd.engine.view import CreatureView, PartyView

MAX_CANDIDATES: Final = 12
_CELLS_PER_ENEMY: Final = 3
_ADJACENT_FT: Final = 5


class Candidate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    cell: Cell
    feet: int
    tags: list[str]


def _parse_cell(key: str) -> Cell:
    x, y = (int(part) for part in key.split(","))
    return x, y


def _row_major(cell: Cell) -> tuple[int, int]:
    return cell[1], cell[0]


def _reaches(grid: GridMap, profile: AttackProfile, origin: Cell, target: Cell) -> bool:
    distance = distance_ft(origin, target)
    if profile.kind == "melee":
        return distance <= profile.reach_ft
    return (
        profile.normal_range_ft is not None
        and distance <= profile.normal_range_ft
        and line_of_sight(grid, origin, target)
    )


def _visible_enemies(view: PartyView, actor: CreatureView) -> list[CreatureView]:
    enemies = [
        creature
        for creature in view.creatures
        if creature.party != actor.party and not creature.dead and creature.health != "down"
    ]
    return sorted(enemies, key=lambda creature: creature.id)


def _tags(
    cell: Cell,
    feet: int,
    grid: GridMap,
    profiles: list[AttackProfile],
    enemies: list[CreatureView],
    move: MoveOption | None,
    generated_for: list[str],
    labels: list[str],
) -> list[str]:
    tags = [f"{feet} ft"]
    tags.extend(f"adjacent to {enemy.id}" for enemy in enemies if distance_ft(cell, enemy.position) <= _ADJACENT_FT)
    tags.extend(
        f"{distance_ft(cell, enemy.position)} ft from {enemy.id}" for enemy in enemies if enemy.id in generated_for
    )
    tags.extend(
        f"in range of {enemy.id} with {profile.id}"
        for enemy in enemies
        for profile in profiles
        if _reaches(grid, profile, cell, enemy.position)
    )
    tactics = move.tactics.get(f"{cell[0]},{cell[1]}") if move is not None else None
    if tactics is not None:
        tags.extend(f"provokes OA from {enemy_id}" for enemy_id in tactics.provokes)
        tags.extend(f"{mode.mode} on {mode.target} with {mode.attack}" for mode in tactics.attack_modes)
    tags.extend(labels)
    return tags


def _hunting_cells(view: PartyView, origin: Cell, reachable: dict[Cell, int]) -> dict[Cell, list[str]]:
    """Per sighting (creature-id order): the reachable cell nearest to it, if nearer than `origin`."""
    hunting: dict[Cell, list[str]] = {}
    for sighting in sorted(view.last_seen, key=lambda sighting: sighting.creature):
        closer = [cell for cell in reachable if distance_ft(cell, sighting.cell) < distance_ft(origin, sighting.cell)]
        if closer:
            best = min(closer, key=lambda cell: (distance_ft(cell, sighting.cell), reachable[cell], *_row_major(cell)))
            hunting.setdefault(best, []).append(sighting.creature)
    return hunting


def candidate_cells(view: PartyView, pending: PendingChoice, actor_id: str) -> list[Candidate]:
    """P0 is the current cell, then attack cells, cells toward sightings and one retreat. Capped at MAX_CANDIDATES."""
    actor = next(creature for creature in view.creatures if creature.id == actor_id)
    move = next((option for option in pending.options if isinstance(option, MoveOption)), None)
    grid = GridMap(width=view.width, height=view.height, walls=frozenset(view.walls))
    profiles = actor.details.attacks if actor.details is not None else []
    enemies = _visible_enemies(view, actor)
    reachable = {_parse_cell(key): feet for key, feet in move.reachable.items()} if move is not None else {}
    reachable.pop(actor.position, None)

    generated_for: dict[Cell, list[str]] = {}
    for enemy in enemies:
        in_reach = [
            cell for cell in reachable if any(_reaches(grid, profile, cell, enemy.position) for profile in profiles)
        ]
        in_reach.sort(key=lambda cell: (reachable[cell], *_row_major(cell)))
        for cell in in_reach[:_CELLS_PER_ENEMY]:
            generated_for.setdefault(cell, []).append(enemy.id)

    retreat: Cell | None = None
    if enemies and reachable:

        def nearest(cell: Cell) -> int:
            return min(distance_ft(cell, enemy.position) for enemy in enemies)

        retreat = min(reachable, key=lambda cell: (-nearest(cell), reachable[cell], *_row_major(cell)))

    hunting = _hunting_cells(view, actor.position, reachable)
    room = MAX_CANDIDATES - 1 - (retreat is not None)
    hunt_cells = [cell for cell in hunting if cell != retreat][:room]
    attack_cells = [cell for cell in generated_for if cell != retreat and cell not in hunting]
    attack_cells = attack_cells[: room - len(hunt_cells)]
    ordered: list[Cell] = [actor.position, *attack_cells, *hunt_cells]
    if retreat is not None:
        ordered.append(retreat)

    candidates: list[Candidate] = []
    for index, cell in enumerate(ordered):
        labels = (["stay"] if index == 0 else []) + (["retreat"] if cell == retreat else [])
        labels += [f"toward last seen {creature_id}" for creature_id in hunting.get(cell, [])]
        feet = 0 if index == 0 else reachable[cell]
        tags = _tags(cell, feet, grid, profiles, enemies, move, generated_for.get(cell, []), labels)
        candidates.append(Candidate(id=f"P{index}", cell=cell, feet=feet, tags=tags))
    return candidates
