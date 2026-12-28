"""A simple deterministic policy: cast, else attack the nearest enemy, else close in or hunt, else end the turn."""

from dnd.agents.candidates import best_aim, worth_aiming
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
    OpportunityAttackChoice,
    OpportunityAttackOption,
    PendingChoice,
    SimpleChoice,
)
from dnd.engine.geometry import distance_ft
from dnd.engine.view import CreatureView, PartyView


class BasicPolicy:
    def __init__(self) -> None:
        self._cancelled: set[tuple[str, int, str]] = set()  # (actor id, round, spell) of aims that found no target

    async def choose(self, view: PartyView, pending: PendingChoice) -> Choice:
        if pending.kind == "reaction":
            return self._reaction(pending)
        if pending.kind == "aim":
            return self._aim(view, pending)
        actor = next(creature for creature in view.creatures if creature.id == pending.actor)
        enemies = [creature for creature in view.creatures if creature.party != actor.party and not creature.dead]

        spell = self._cast(view, pending, actor, enemies)
        if spell is not None:
            return spell

        for option in pending.options:
            if isinstance(option, AttackOption):
                targets = [enemy for enemy in enemies if enemy.id in option.targets]
                if targets:
                    target = min(targets, key=lambda enemy: (distance_ft(actor.position, enemy.position), enemy.id))
                    return AttackChoice(attack=option.attack, target=target.id)

        move = next((option for option in pending.options if isinstance(option, MoveOption)), None)
        goal = self._goal(actor, enemies, view)
        if move is not None and goal is not None:
            destination = self._closing_cell(actor.position, goal, move)
            if destination is not None:
                return MoveChoice(to=destination)
        return SimpleChoice(type="end_turn")

    def _aim(self, view: PartyView, pending: PendingChoice) -> Choice:
        option = next(option for option in pending.options if isinstance(option, AimOption))
        best = best_aim(view, option, pending.actor)
        if best is None:
            self._cancelled.add((pending.actor, view.round, option.spell))
            return SimpleChoice(type="cancel")
        return AimChoice(at=best[0], sculpt=best[1])

    def _cast(
        self, view: PartyView, pending: PendingChoice, actor: CreatureView, enemies: list[CreatureView]
    ) -> Choice | None:
        """The lowest-slot area spell that may hit a group, else the first cantrip at the nearest target."""
        casts = [option for option in pending.options if isinstance(option, CastOption)]
        areas = [option for option in casts if option.target == "area" and option.slots]
        for option in sorted(areas, key=lambda option: (min(option.slots), option.spell)):
            if (actor.id, view.round, option.spell) not in self._cancelled and worth_aiming(view, option, actor.id):
                return CastChoice(spell=option.spell, slot=min(option.slots))
        for option in casts:
            targets = [enemy for enemy in enemies if enemy.id in option.targets]
            if option.level == 0 and option.target == "creature" and targets:
                target = min(targets, key=lambda enemy: (distance_ft(actor.position, enemy.position), enemy.id))
                return CastChoice(spell=option.spell, targets=[target.id])
        return None

    @staticmethod
    def _goal(actor: CreatureView, enemies: list[CreatureView], view: PartyView) -> Cell | None:
        """The nearest visible enemy, else the newest sighting (then nearest, then id), else nothing."""
        if enemies:
            nearest = min(enemies, key=lambda enemy: (distance_ft(actor.position, enemy.position), enemy.id))
            return nearest.position
        if view.last_seen:
            newest = min(
                view.last_seen,
                key=lambda sighting: (-sighting.round, distance_ft(actor.position, sighting.cell), sighting.creature),
            )
            return newest.cell
        return None

    @staticmethod
    def _reaction(pending: PendingChoice) -> Choice:
        for option in pending.options:
            if isinstance(option, OpportunityAttackOption):
                return OpportunityAttackChoice(attack=option.attack, target=option.target)
        return SimpleChoice(type="decline")

    @staticmethod
    def _closing_cell(origin: Cell, goal: Cell, move: MoveOption) -> Cell | None:
        """The reachable cell nearest to `goal` (ties: feet, y, x), if it is nearer than `origin`."""
        current = distance_ft(origin, goal)
        best: tuple[int, int, int, int] | None = None
        for key, feet in move.reachable.items():
            x, y = (int(part) for part in key.split(","))
            rank = (distance_ft((x, y), goal), feet, y, x)
            if rank[0] < current and (best is None or rank < best):
                best = rank
        return None if best is None else (best[3], best[2])
