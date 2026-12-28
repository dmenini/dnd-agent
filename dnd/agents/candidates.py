"""Candidate destination cells for an LLM-controlled NPC, labeled P0, P1, … with tactical tags."""

from typing import Final

from pydantic import BaseModel, ConfigDict

from dnd.content import Cell
from dnd.engine.choices import AimOption, CastOption, MoveOption, PendingChoice
from dnd.engine.geometry import GridMap, distance_ft, line_of_sight
from dnd.engine.profiles import AttackProfile
from dnd.engine.view import CreatureView, PartyView

MAX_CANDIDATES: Final = 12
_CELLS_PER_ENEMY: Final = 3
_ADJACENT_FT: Final = 5
_ALLY_PENALTY: Final = 1000
_MIN_ENEMIES_HIT: Final = 2


class Candidate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    cell: Cell
    feet: int
    tags: list[str]


def _parse_cell(key: str) -> Cell:
    x, y = (int(part) for part in key.split(","))
    return x, y


def _view_grid(view: PartyView) -> GridMap:
    return GridMap(width=view.width, height=view.height, walls=frozenset(view.walls))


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
    grid = _view_grid(view)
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


def decode_aim(option: AimOption, key: str, width: int, height: int) -> frozenset[Cell]:
    """The cells an aim hits: `cells[key]`, else the template around the aim cell minus blocked offsets, on the map."""
    if key in option.cells:
        hit = list(option.cells[key])
    else:
        origin = _parse_cell(key)
        blocked = set(option.aims.get(key, []))
        hit = [
            (origin[0] + dx, origin[1] + dy) for index, (dx, dy) in enumerate(option.template) if index not in blocked
        ]
        if not option.template:
            hit = [origin]
    return frozenset((x, y) for x, y in hit if 0 <= x < width and 0 <= y < height)


class _AimHits(BaseModel):
    """Known living creatures in one aim. Sculptable allies are in the caster's line of sight; exposed ones are not."""

    model_config = ConfigDict(frozen=True)

    enemies: list[str]
    sculptable: list[str]
    exposed: list[str]

    def allies_hit(self, sculpt_max: int) -> int:
        """Allies the spell still hits after the caster sculpts as many as it can."""
        return len(self.exposed) + max(0, len(self.sculptable) - sculpt_max)


def _aim_hits(view: PartyView, grid: GridMap, option: AimOption, actor_id: str, key: str) -> _AimHits:
    """Known living enemies and allies (the caster is an ally) in an aim, each sorted by id."""
    actor = next(creature for creature in view.creatures if creature.id == actor_id)
    cells = decode_aim(option, key, view.width, view.height)
    inside = [creature for creature in view.creatures if not creature.dead and creature.position in cells]
    allies = sorted((creature for creature in inside if creature.party == actor.party), key=lambda ally: ally.id)
    return _AimHits(
        enemies=sorted(creature.id for creature in inside if creature.party != actor.party),
        sculptable=[ally.id for ally in allies if line_of_sight(grid, actor.position, ally.position)],
        exposed=[ally.id for ally in allies if not line_of_sight(grid, actor.position, ally.position)],
    )


def _ranked_hits(view: PartyView, option: AimOption, actor_id: str) -> list[tuple[str, _AimHits]]:
    """Every aim with its hits, best first: see `score_aims`. Each aim is decoded once."""
    grid = _view_grid(view)
    ranked: list[tuple[tuple[int, int, str], str, _AimHits]] = []
    for key in option.aims.keys() | option.cells.keys():
        hits = _aim_hits(view, grid, option, actor_id, key)
        allies = len(hits.sculptable) + len(hits.exposed)
        ranked.append(
            ((-(len(hits.enemies) - hits.allies_hit(option.sculpt_max) * _ALLY_PENALTY), allies, key), key, hits)
        )
    return [(key, hits) for _, key, hits in sorted(ranked, key=lambda item: item[0])]


def score_aims(view: PartyView, option: AimOption, actor_id: str) -> list[tuple[str, int, int]]:
    """(aim key, known enemies hit, known allies in the area), best first.

    Allies the caster cannot sculpt (beyond `sculpt_max`, or out of its line of sight) cost a lot. Ties go to fewer
    allies, then the key.
    """
    return [
        (key, len(hits.enemies), len(hits.sculptable) + len(hits.exposed))
        for key, hits in _ranked_hits(view, option, actor_id)
    ]


def best_aim(
    view: PartyView, option: AimOption, actor_id: str, focus: str | None = None
) -> tuple[Cell, list[str]] | None:
    """The best qualifying aim and the allies to sculpt out of it, or None.

    An aim qualifies when it hits at least two known enemies and every known ally in it can be sculpted: no more than
    `sculpt_max` of them, all in the caster's line of sight. With `focus`, the best qualifying aim that hits that
    creature wins; else the best qualifying aim.
    """
    qualifying = [
        (key, hits)
        for key, hits in _ranked_hits(view, option, actor_id)
        if len(hits.enemies) >= _MIN_ENEMIES_HIT and hits.allies_hit(option.sculpt_max) == 0
    ]
    preferred = [item for item in qualifying if focus is not None and focus in item[1].enemies]
    chosen = (preferred or qualifying)[:1]
    return None if not chosen else (_parse_cell(chosen[0][0]), chosen[0][1].sculptable)


def worth_aiming(view: PartyView, option: CastOption, actor_id: str) -> bool:
    """True if at least two known enemies are within the spell's range plus its size, so an aim may exist."""
    actor = next(creature for creature in view.creatures if creature.id == actor_id)
    reach = option.range_ft + (option.size_ft or 0)
    near = [
        creature
        for creature in view.creatures
        if creature.party != actor.party
        and not creature.dead
        and distance_ft(actor.position, creature.position) <= reach
    ]
    return len(near) >= _MIN_ENEMIES_HIT
