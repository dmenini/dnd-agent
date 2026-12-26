from collections.abc import Callable

import pytest

from dnd.agents.memory import Memory, describe_event
from dnd.engine import party_view
from dnd.engine.dice import D20Result
from dnd.engine.events import (
    UNKNOWN,
    AttackRolled,
    CreatureDowned,
    DamageDealt,
    EncounterEnded,
    Event,
    Moved,
    TurnStarted,
)
from dnd.engine.state import GameState
from dnd.engine.view import PartyView

Arena = Callable[..., tuple[GameState, list[Event]]]

ROWS = ["#########", "#.......#", "#.......#", "#.......#", "#########"]
MEMBERS = [("a", "hero", "character", "aria", (2, 2)), ("b", "wolf", "monster", "wolf", (4, 2))]


def _view(arena: Arena, round_number: int) -> PartyView:
    state, _ = arena(ROWS, MEMBERS, forced_rolls=[20, 1])
    return party_view(state, "a").model_copy(update={"round": round_number})


def _attack(actor: str, target: str, *, hit: bool) -> AttackRolled:
    d20 = D20Result(mode="normal", rolls=[12], kept=12)
    return AttackRolled(
        actor=actor, target=target, attack="bite", d20=d20, contributions=[], total=None, target_ac=None, hit=hit,
        crit=False,
    )  # fmt: skip


def test_memory_keeps_last_two_rounds(arena: Arena) -> None:
    memory = Memory()
    for round_number in range(1, 5):
        memory.record(_view(arena, round_number), [Moved(actor="hero", path=[(round_number, 1)], feet=5)])
    assert memory.lines(4) == ["Aria moved to (3,1)", "Aria moved to (4,1)"]


def test_memory_never_names_unknown_actor(arena: Arena) -> None:
    memory = Memory()
    events: list[Event] = [
        _attack(UNKNOWN, "hero", hit=False),
        DamageDealt(
            target="hero", source=UNKNOWN, amount=6, raw_amount=None, damage_type="piercing", dice=[],
            contributions=[], adjustment="none",
        ),
        CreatureDowned(target="hero", dead=False),
        TurnStarted(actor="wolf", round=1),
    ]  # fmt: skip
    memory.record(_view(arena, 1), events)
    lines = memory.lines(1)
    assert len(lines) == 3
    assert all(UNKNOWN not in line for line in lines)
    assert lines[0] == "an unseen enemy attacked Aria with bite: miss"
    assert "6 piercing" in lines[1]
    assert lines[2] == "Aria went down"


def test_memory_includes_own_plan_note(arena: Arena) -> None:
    memory = Memory()
    memory.note_plan(2, "flank the wolf", "I circle left")
    assert memory.lines(2) == ['you planned: flank the wolf — "I circle left"']
    assert memory.lines(3) == memory.lines(2)
    assert memory.lines(4) == []


@pytest.mark.parametrize(
    ("event", "line"),
    [
        (
            EncounterEnded(result="disengaged", winner=None, round=4),
            "The parties lost track of each other and regroup.",
        ),
        (EncounterEnded(winner="heroes", round=4), "Encounter over: Heroes win."),
    ],
)
def test_describe_encounter_end(event: EncounterEnded, line: str) -> None:
    assert describe_event({"heroes": "Heroes"}, event) == line
