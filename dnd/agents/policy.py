"""A simple deterministic policy: attack the nearest enemy, else close in, else end the turn."""

from dnd.content import Cell
from dnd.engine.choices import (
    AttackChoice,
    AttackOption,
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
    async def choose(self, view: PartyView, pending: PendingChoice) -> Choice:
        if pending.kind == "reaction":
            return self._reaction(pending)
        actor = next(creature for creature in view.creatures if creature.id == pending.actor)
        enemies = [creature for creature in view.creatures if creature.party != actor.party and not creature.dead]

        for option in pending.options:
            if isinstance(option, AttackOption):
                targets = [enemy for enemy in enemies if enemy.id in option.targets]
                if targets:
                    target = min(targets, key=lambda enemy: (distance_ft(actor.position, enemy.position), enemy.id))
                    return AttackChoice(attack=option.attack, target=target.id)

        move = next((option for option in pending.options if isinstance(option, MoveOption)), None)
        if move is not None and enemies:
            destination = self._closing_cell(actor, enemies, move)
            if destination is not None:
                return MoveChoice(to=destination)
        return SimpleChoice(type="end_turn")

    @staticmethod
    def _reaction(pending: PendingChoice) -> Choice:
        for option in pending.options:
            if isinstance(option, OpportunityAttackOption):
                return OpportunityAttackChoice(attack=option.attack, target=option.target)
        return SimpleChoice(type="decline")

    @staticmethod
    def _closing_cell(actor: CreatureView, enemies: list[CreatureView], move: MoveOption) -> Cell | None:
        nearest = min(enemies, key=lambda enemy: (distance_ft(actor.position, enemy.position), enemy.id))
        current = distance_ft(actor.position, nearest.position)
        best: tuple[int, int, int, int] | None = None
        for key, feet in move.reachable.items():
            x, y = (int(part) for part in key.split(","))
            rank = (distance_ft((x, y), nearest.position), feet, y, x)
            if rank[0] < current and (best is None or rank < best):
                best = rank
        return None if best is None else (best[3], best[2])
