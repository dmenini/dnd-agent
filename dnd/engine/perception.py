"""What a party perceives of events: fog of war for events, as `party_view` is for state."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import assert_never

from dnd.content import Cell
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
    DeathSaveRolled,
    EncounterEnded,
    Event,
    Healed,
    InitiativeRolled,
    Moved,
    Pushed,
    ReactionOffered,
    ResourceSpent,
    SavingThrowRolled,
    SpellCast,
    SummonAppeared,
    SummonEnded,
    Teleported,
    TurnEnded,
    TurnStarted,
)
from dnd.engine.state import GameState
from dnd.engine.stealth import HIDDEN, is_hidden
from dnd.engine.visibility import sees


@dataclass(frozen=True)
class _Perceiver:
    """One party looking at the states before and after a step."""

    before: GameState
    after: GameState
    party: str

    def is_creature(self, creature_id: str) -> bool:
        return creature_id in self.after.creatures

    def owns(self, creature_id: str) -> bool:
        creature = self.after.creatures.get(creature_id)
        return creature is not None and creature.party == self.party

    def sees(self, cell: Cell) -> bool:
        return sees(self.before, self.party, cell) or sees(self.after, self.party, cell)

    def knows(self, creature_id: str) -> bool:
        if self.owns(creature_id):
            return True
        if self.hidden_throughout(creature_id):
            return False
        return any(
            creature_id in state.creatures and sees(state, self.party, state.creatures[creature_id].position)
            for state in (self.before, self.after)
        )

    def hidden_throughout(self, creature_id: str) -> bool:
        """True if the creature is hidden in both states: a creature that hides or is found in this step is known."""
        return all(
            creature_id in state.creatures and is_hidden(state.creatures[creature_id])
            for state in (self.before, self.after)
        )

    def was_hidden(self, creature_id: str) -> bool:
        creature = self.before.creatures.get(creature_id)
        return creature is not None and is_hidden(creature)

    def name(self, creature_id: str) -> str:
        return creature_id if self.knows(creature_id) else UNKNOWN


def party_events(
    before: GameState, after: GameState, party: str, events: Sequence[Event], *, debug: bool = False
) -> list[Event]:
    """The events of one step that the party perceives, with foreign numbers and unknown creatures redacted.

    `before` and `after` are the states around the step that produced `events`. `debug=True` keeps everything.
    """
    if debug:
        return list(events)
    perceiver = _Perceiver(before, after, party)
    return [perceived for event in events if (perceived := _perceive(perceiver, event)) is not None]


def _perceive(perceiver: _Perceiver, event: Event) -> Event | None:  # noqa: C901, PLR0911, PLR0912
    match event:
        case InitiativeRolled():
            return event.model_copy(update={"order": [entry for entry in event.order if perceiver.knows(entry.actor)]})
        case TurnStarted() | TurnEnded() | ActionTaken() | SpellCast() | DeathSaveRolled() | ConcentrationEnded():
            return event if perceiver.knows(event.actor) else None
        case SavingThrowRolled():
            if not perceiver.knows(event.actor):
                return None
            return (
                event if perceiver.owns(event.actor) else event.model_copy(update={"contributions": [], "total": None})
            )
        case AbilityCheckRolled():
            return event if perceiver.owns(event.actor) else None
        case ConditionAdded() | ConditionRemoved() if event.condition == HIDDEN:
            return event if perceiver.owns(event.target) else None
        case CreatureDowned() | ConditionAdded() | ConditionRemoved():
            return event if perceiver.knows(event.target) else None
        case Moved():
            return _perceive_move(perceiver, event)
        case Pushed():
            return _perceive_push(perceiver, event)
        case Teleported():
            return _perceive_teleport(perceiver, event)
        case SummonAppeared():
            return _perceive_summon(perceiver, event)
        case SummonEnded():
            return event if perceiver.knows(event.summon) else None
        case AttackRolled():
            return _perceive_attack(perceiver, event)
        case DamageDealt():
            return _perceive_damage(perceiver, event)
        case Healed():
            return _perceive_healing(perceiver, event)
        case ResourceSpent():
            return event if perceiver.owns(event.actor) else None
        case ReactionOffered():
            if not perceiver.owns(event.actor):
                return None
            return event.model_copy(update={"against": perceiver.name(event.against)})
        case EncounterEnded():
            return event
        case _:
            assert_never(event)


def _perceive_move(perceiver: _Perceiver, event: Moved) -> Moved | None:
    if perceiver.owns(event.actor):
        return event
    if perceiver.hidden_throughout(event.actor):
        return None
    path = event.path[-1:] if perceiver.was_hidden(event.actor) else event.path  # a found hider just appears
    seen = [cell for cell in path if perceiver.sees(cell)]
    if not seen:
        return None
    return event.model_copy(update={"actor": perceiver.name(event.actor), "path": seen})


def _perceive_push(perceiver: _Perceiver, event: Pushed) -> Pushed | None:
    if perceiver.owns(event.actor):
        return event
    if perceiver.hidden_throughout(event.actor):
        return None
    seen = [cell for cell in event.path if perceiver.sees(cell)]
    if not seen:
        return None
    return event.model_copy(update={"actor": perceiver.name(event.actor), "by": perceiver.name(event.by), "path": seen})


def _perceive_teleport(perceiver: _Perceiver, event: Teleported) -> Teleported | None:
    if perceiver.owns(event.actor):
        return event
    if perceiver.hidden_throughout(event.actor):
        return None
    from_cell = event.from_cell if event.from_cell is not None and perceiver.sees(event.from_cell) else None
    to = event.to if event.to is not None and perceiver.sees(event.to) else None
    if from_cell is None and to is None:
        return None
    return event.model_copy(update={"actor": perceiver.name(event.actor), "from_cell": from_cell, "to": to})


def _perceive_summon(perceiver: _Perceiver, event: SummonAppeared) -> SummonAppeared | None:
    if not (perceiver.owns(event.owner) or perceiver.sees(event.cell)):
        return None
    # The summon stands on a seen or owned cell, so its name is known even when the owner stays redacted.
    summon = perceiver.name(event.summon)
    name = event.name if summon != UNKNOWN else UNKNOWN
    return event.model_copy(update={"owner": perceiver.name(event.owner), "summon": summon, "name": name})


def _perceive_attack(perceiver: _Perceiver, event: AttackRolled) -> AttackRolled | None:
    if not (perceiver.knows(event.actor) or perceiver.knows(event.target)):
        return None
    update: dict[str, object] = {"actor": perceiver.name(event.actor), "target": perceiver.name(event.target)}
    if not perceiver.owns(event.actor):
        update |= {"contributions": [], "total": None}
    if not perceiver.owns(event.target):
        update["target_ac"] = None
    return event.model_copy(update=update)


def _perceive_damage(perceiver: _Perceiver, event: DamageDealt) -> DamageDealt | None:
    if not perceiver.knows(event.target):
        return None
    if not perceiver.is_creature(event.source):
        return event
    update: dict[str, object] = {"source": perceiver.name(event.source)}
    if not perceiver.owns(event.source):
        update |= {"dice": [], "contributions": [], "raw_amount": None}
    return event.model_copy(update=update)


def _perceive_healing(perceiver: _Perceiver, event: Healed) -> Healed | None:
    if not perceiver.knows(event.target):
        return None
    update: dict[str, object] = {}
    if perceiver.is_creature(event.source):
        update["source"] = perceiver.name(event.source)
    if not perceiver.owns(event.target):
        update |= {"dice": [], "rolled": None}
    return event.model_copy(update=update)
