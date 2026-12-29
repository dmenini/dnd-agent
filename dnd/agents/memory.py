"""A short, bounded log of what an NPC's party saw in the last rounds."""

from dnd.engine.events import (
    UNKNOWN,
    AbilityCheckRolled,
    ActionTaken,
    AttackRolled,
    ConcentrationEnded,
    ConditionAdded,
    ConditionRemoved,
    CreatureDowned,
    DamageDealt,
    EncounterEnded,
    Event,
    Healed,
    Moved,
    Pushed,
    SavingThrowRolled,
    SpellCast,
    SummonAppeared,
    SummonEnded,
    Teleported,
)
from dnd.engine.view import PartyView

_UNSEEN = "an unseen enemy"


def describe_event(names: dict[str, str], event: Event) -> str | None:  # noqa: C901, PLR0911, PLR0912
    def who(creature_id: str) -> str:
        return _UNSEEN if creature_id == UNKNOWN else names.get(creature_id, creature_id)

    match event:
        case Moved():
            x, y = event.path[-1]
            return f"{who(event.actor)} moved to ({x},{y})"
        case Pushed():
            x, y = event.path[-1]
            return f"{who(event.actor)} was pushed by {who(event.by)} to ({x},{y})"
        case Teleported():
            if event.to is None:
                return f"{who(event.actor)} vanishes"
            if event.from_cell is None:
                return f"{who(event.actor)} appears at ({event.to[0]},{event.to[1]})"
            return f"{who(event.actor)} teleported to ({event.to[0]},{event.to[1]})"
        case ActionTaken():
            return f"{who(event.actor)} used {event.action}"
        case SpellCast():
            return f"{who(event.actor)} cast {event.spell}"
        case AttackRolled():
            outcome = "crit" if event.crit else "hit" if event.hit else "miss"
            return f"{who(event.actor)} attacked {who(event.target)} with {event.attack}: {outcome}"
        case SavingThrowRolled():
            return f"{who(event.actor)} {'passed' if event.success else 'failed'} a {event.ability} save"
        case AbilityCheckRolled():
            return f"{who(event.actor)} made a {event.skill or event.ability} check"
        case DamageDealt():
            return f"{who(event.target)} took {event.amount} {event.damage_type} damage from {who(event.source)}"
        case Healed():
            return f"{who(event.target)} healed {event.amount} from {who(event.source)}"
        case ConditionAdded():
            return f"{who(event.target)} became {event.condition}"
        case ConditionRemoved():
            return f"{who(event.target)} is no longer {event.condition}"
        case SummonAppeared():
            x, y = event.cell
            summon = _UNSEEN if event.summon == UNKNOWN else event.name
            return f"{who(event.owner)} summoned {summon} at ({x},{y}) with {event.spell}"
        case SummonEnded():
            return f"{event.name} vanished ({event.reason})"
        case ConcentrationEnded():
            return f"{who(event.actor)} stopped concentrating on {event.spell}"
        case CreatureDowned():
            return f"{who(event.target)} {'died' if event.dead else 'went down'}"
        case EncounterEnded(result="disengaged"):
            return "The parties lost track of each other and regroup."
        case EncounterEnded():
            return f"Encounter over: {names.get(event.winner or '', event.winner)} win."
        case _:
            return None


class Memory:
    """Keeps one line per meaningful event for the last `rounds` rounds."""

    def __init__(self, rounds: int = 2) -> None:
        self._rounds = rounds
        self._entries: list[tuple[int, str]] = []

    def record(self, view: PartyView, events: list[Event]) -> None:
        names = {creature.id: creature.name for creature in view.creatures}
        for event in events:
            line = describe_event(names, event)
            if line is not None:
                self._entries.append((view.round, line))
        self._drop_older_than(view.round)

    def note_plan(self, round_number: int, intent: str, narration: str) -> None:
        self._entries.append((round_number, f'you planned: {intent} — "{narration}"'))
        self._drop_older_than(round_number)

    def lines(self, current_round: int) -> list[str]:
        return [line for round_number, line in self._entries if round_number > current_round - self._rounds]

    def _drop_older_than(self, current_round: int) -> None:
        self._entries = [entry for entry in self._entries if entry[0] > current_round - self._rounds]
