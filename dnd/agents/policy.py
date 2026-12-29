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
    SimpleOption,
    SummonAttackChoice,
    SummonAttackOption,
    SummonMoveChoice,
    SummonMoveOption,
    UseChoice,
    UseOption,
    simple_choice_for,
)
from dnd.engine.geometry import distance_ft
from dnd.engine.view import CreatureView, PartyView

MIN_BLESSED = 2  # allies a buff must reach to be worth a concentration
RECKLESS_ACTION = "reckless_attack"  # offered only before the first attack of the turn
RAGE_ACTION = "rage"  # the plain rage; Frenzied Rage costs a level of exhaustion, so the policy never picks it
DEFAULT_REACH_FT = 5


class BasicPolicy:
    def __init__(self) -> None:
        self._cancelled: set[tuple[str, int, str]] = set()  # (actor id, round, spell) of aims that found no target
        self._summoning: set[tuple[str, str]] = set()  # (actor id, spell) of summon casts waiting for their aim

    async def choose(self, view: PartyView, pending: PendingChoice) -> Choice:
        if pending.kind == "reaction":
            return self._reaction(pending)
        if pending.kind == "aim":
            return self._aim(view, pending)
        actor = next(creature for creature in view.creatures if creature.id == pending.actor)
        enemies = [creature for creature in view.creatures if creature.party != actor.party and not creature.dead]

        attacks = [option for option in pending.options if isinstance(option, AttackOption)]
        prepared = (
            self._rage(pending, actor, enemies)
            or self._reckless(pending, actor, enemies, attacks)
            or self._cast(view, pending, actor, enemies)
            or self._hide(pending, enemies, attacks)
        )
        if prepared is not None:
            return prepared

        candidates = [
            (option, enemy)
            for option in pending.options
            if isinstance(option, AttackOption)
            for enemy in enemies
            if enemy.id in option.targets
        ]
        if candidates:
            # A downed enemy only after every enemy that is still up; then the action attack before the bonus attack.
            option, target = min(
                candidates,
                key=lambda pair: (
                    pair[1].health == "down",
                    pair[0].cost != "action",
                    distance_ft(actor.position, pair[1].position),
                    pair[1].id,
                ),
            )
            return AttackChoice(
                attack=option.attack,
                target=target.id,
                bonus=option.cost == "bonus_action",
            )
        if (command := self._command_attack(pending, view, enemies)) is not None:
            return command

        return (
            self._close_in(pending, view, actor, enemies)
            or self._command_move(pending, view, enemies)
            or SimpleChoice(type="end_turn")
        )

    def _close_in(
        self, pending: PendingChoice, view: PartyView, actor: CreatureView, enemies: list[CreatureView]
    ) -> Choice | None:
        move = next((option for option in pending.options if isinstance(option, MoveOption)), None)
        goal = self._goal(actor, enemies, view)
        if move is None or goal is None:
            return None
        destination = self._closing_cell(actor.position, goal, self._reachable_cells(move))
        return None if destination is None else MoveChoice(to=destination)

    @staticmethod
    def _command_attack(pending: PendingChoice, view: PartyView, enemies: list[CreatureView]) -> Choice | None:
        """Command a summon to attack the known foe nearest to it, if any attack option can reach one."""
        positions = {creature.id: creature.position for creature in view.creatures}
        candidates = [
            (option, enemy)
            for option in pending.options
            if isinstance(option, SummonAttackOption) and option.summon in positions
            for enemy in enemies
            if enemy.id in option.targets
        ]
        if not candidates:
            return None
        option, target = min(
            candidates,
            key=lambda pair: (
                pair[1].health == "down",
                distance_ft(positions[pair[0].summon], pair[1].position),
                pair[1].id,
                pair[0].attack,
            ),
        )
        return SummonAttackChoice(summon=option.summon, target=target.id, attack=option.attack)

    def _command_move(self, pending: PendingChoice, view: PartyView, enemies: list[CreatureView]) -> Choice | None:
        """Command a summon to the offered cell nearest to the foe nearest to it. Stops when no cell is nearer."""
        positions = {creature.id: creature for creature in view.creatures}
        for option in pending.options:
            if not isinstance(option, SummonMoveOption) or option.summon not in positions:
                continue
            summon = positions[option.summon]
            goal = self._goal(summon, enemies, view)
            if goal is None:
                continue
            destination = self._closing_cell(summon.position, goal, self._reachable_cells(option))
            if destination is not None:
                return SummonMoveChoice(summon=option.summon, to=destination)
        return None

    @staticmethod
    def _reachable_cells(move: MoveOption | SummonMoveOption) -> list[tuple[Cell, int]]:
        return [(_cell(key), feet) for key, feet in move.reachable.items()]

    @staticmethod
    def _hide(pending: PendingChoice, enemies: list[CreatureView], attacks: list[AttackOption]) -> Choice | None:
        """Hide with a bonus action (Cunning Action) while no attack can reach an enemy yet. Never spends the action."""
        offered = [
            option
            for option in pending.options
            if isinstance(option, SimpleOption) and option.type == "hide" and option.cost == "bonus_action"
        ]
        if not offered or not enemies:
            return None
        enemy_ids = {enemy.id for enemy in enemies}
        if any(enemy_ids & set(option.targets) for option in attacks):
            return None
        return simple_choice_for(offered[0])

    @classmethod
    def _reckless(
        cls, pending: PendingChoice, actor: CreatureView, enemies: list[CreatureView], attacks: list[AttackOption]
    ) -> Choice | None:
        """Attack recklessly above half hit points, when an attack can reach an enemy."""
        option = next(
            (item for item in pending.options if isinstance(item, UseOption) and item.action == RECKLESS_ACTION), None
        )
        if option is None or not option.targets or not cls._healthy(actor):
            return None
        enemy_ids = {enemy.id for enemy in enemies}
        if not any(enemy_ids & set(attack.targets) for attack in attacks):
            return None
        return UseChoice(action=RECKLESS_ACTION, target=option.targets[0])

    @staticmethod
    def _healthy(actor: CreatureView) -> bool:
        """True above half hit points (a reckless attacker takes hits at advantage)."""
        return actor.details is not None and actor.details.hp * 2 > actor.details.max_hp

    @staticmethod
    def _rage(pending: PendingChoice, actor: CreatureView, enemies: list[CreatureView]) -> Choice | None:
        """Rage when a known hostile that is not down is within the movement left plus the longest melee reach."""
        option = next(
            (item for item in pending.options if isinstance(item, UseOption) and item.action == RAGE_ACTION), None
        )
        if option is None or not option.targets:
            return None
        details = actor.details
        movement_left = details.budget.movement_left_ft if details is not None else 0
        attacks = details.attacks if details is not None else []
        reach = max((attack.reach_ft for attack in attacks if attack.kind == "melee"), default=DEFAULT_REACH_FT)
        if any(
            enemy.health != "down" and distance_ft(actor.position, enemy.position) <= movement_left + reach
            for enemy in enemies
        ):
            return UseChoice(action=RAGE_ACTION, target=option.targets[0])
        return None

    def _aim(self, view: PartyView, pending: PendingChoice) -> Choice:
        option = next(option for option in pending.options if isinstance(option, AimOption))
        if (pending.actor, option.spell) in self._summoning:
            self._summoning.discard((pending.actor, option.spell))
            return self._summon_aim(view, option, pending.actor)
        best = best_aim(view, option, pending.actor)
        if best is None:
            self._cancelled.add((pending.actor, view.round, option.spell))
            return SimpleChoice(type="cancel")
        return AimChoice(at=best[0], sculpt=best[1])

    def _cast(
        self, view: PartyView, pending: PendingChoice, actor: CreatureView, enemies: list[CreatureView]
    ) -> Choice | None:
        """Heal a bloodied ally, bless a group, cast an area spell at a group, call a summon, else a damage cantrip."""
        casts = [option for option in pending.options if isinstance(option, CastOption)]
        return (
            self._heal(view, casts, actor)
            or self._bless(casts, actor)
            or self._area(view, casts, actor)
            or self._summon(view, casts, actor, enemies)
            or self._cantrip(casts, actor, enemies)
        )

    @staticmethod
    def _heal(view: PartyView, casts: list[CastOption], actor: CreatureView) -> Choice | None:
        """The lowest-slot heal (a bonus action first) on the ally with the lowest share of hit points below half."""
        wounded = {
            creature.id: creature.details.hp / creature.details.max_hp
            for creature in view.creatures
            if creature.party == actor.party
            and creature.details is not None
            and not creature.dead
            and creature.details.hp * 2 < creature.details.max_hp
        }
        heals = [option for option in casts if option.effect == "heal" and wounded.keys() & set(option.targets)]
        if not heals:
            return None
        option = min(heals, key=lambda option: (option.cost != "bonus_action", min(option.slots or [0]), option.spell))
        target = min(wounded.keys() & set(option.targets), key=lambda creature_id: (wounded[creature_id], creature_id))
        return CastChoice(spell=option.spell, slot=min(option.slots) if option.slots else None, targets=[target])

    def _summon(
        self, view: PartyView, casts: list[CastOption], actor: CreatureView, enemies: list[CreatureView]
    ) -> Choice | None:
        """The highest-level summon spell, when a foe is known, the actor has no summon and concentrates on nothing."""
        if not enemies or actor.details is None or actor.details.concentration is not None:
            return None
        if any(creature.summon_owner == actor.id and not creature.dead for creature in view.creatures):
            return None
        summons = [
            option
            for option in casts
            if option.effect == "summon"
            and (option.slots or option.level == 0)
            and (actor.id, view.round, option.spell) not in self._cancelled
        ]
        if not summons:
            return None
        option = max(summons, key=lambda option: (option.level, option.spell))
        if option.target in {"cell", "area"}:
            self._summoning.add((actor.id, option.spell))
        return CastChoice(spell=option.spell, slot=min(option.slots) if option.slots else None)

    def _summon_aim(self, view: PartyView, option: AimOption, actor_id: str) -> Choice:
        """The offered cell nearest to a known foe (then lowest row, then column); cancel when no foe is known."""
        actor = next(creature for creature in view.creatures if creature.id == actor_id)
        foes = [creature.position for creature in view.creatures if creature.party != actor.party and not creature.dead]
        cells = [_cell(key) for key in [*option.aims, *option.cells]]
        if not foes or not cells:
            self._cancelled.add((actor_id, view.round, option.spell))
            return SimpleChoice(type="cancel")
        best = min(cells, key=lambda cell: (min(distance_ft(cell, foe) for foe in foes), cell[1], cell[0]))
        return AimChoice(at=best)

    @staticmethod
    def _bless(casts: list[CastOption], actor: CreatureView) -> Choice | None:
        """A buff on as many allies as it takes (ids sorted), when the actor concentrates on nothing."""
        if actor.details is None or actor.details.concentration is not None:
            return None
        for option in casts:
            if (
                option.effect == "buff"
                and option.target == "creatures"
                and len(option.targets) >= MIN_BLESSED
                and option.slots
            ):
                slot = min(option.slots)
                return CastChoice(spell=option.spell, slot=slot, targets=sorted(option.targets)[: option.count[slot]])
        return None

    def _area(self, view: PartyView, casts: list[CastOption], actor: CreatureView) -> Choice | None:
        areas = [option for option in casts if option.target == "area" and option.slots]
        for option in sorted(areas, key=lambda option: (min(option.slots), option.spell)):
            if (actor.id, view.round, option.spell) not in self._cancelled and worth_aiming(view, option, actor.id):
                return CastChoice(spell=option.spell, slot=min(option.slots))
        return None

    @staticmethod
    def _cantrip(casts: list[CastOption], actor: CreatureView, enemies: list[CreatureView]) -> Choice | None:
        for option in casts:
            targets = [enemy for enemy in enemies if enemy.id in option.targets]
            if option.level == 0 and option.target == "creature" and option.effect == "damage" and targets:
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
    def _closing_cell(origin: Cell, goal: Cell, cells: list[tuple[Cell, int]]) -> Cell | None:
        """The cell nearest to `goal` (ties: feet, y, x), if it is nearer than `origin`."""
        current = distance_ft(origin, goal)
        best: tuple[int, int, int, int] | None = None
        for (x, y), feet in cells:
            rank = (distance_ft((x, y), goal), feet, y, x)
            if rank[0] < current and (best is None or rank < best):
                best = rank
        return None if best is None else (best[3], best[2])


def _cell(key: str) -> Cell:
    x, y = key.split(",")
    return int(x), int(y)
