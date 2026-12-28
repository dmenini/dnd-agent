import pytest

from dnd.agents import BasicPolicy
from dnd.content import ContentDB
from dnd.engine import load_game, new_game, save_game
from dnd.engine.events import Event, Healed
from dnd.engine.perception import party_events
from dnd.engine.state import GameState
from dnd.server.session import Step, run_session

TROLL = "briar_troll_1"
MIN_ROUNDS = 2
WOUND = 20
HIDDEN_CELL = (12, 7)  # behind a wall from every hero start cell


async def _play(content: ContentDB, seed: int, *, troll_wound: int = 0) -> tuple[GameState, list[Step]]:
    state, _ = new_game(content, "briar_hollow", seed)
    troll = state.creatures[TROLL]
    state = state.model_copy(
        update={"creatures": {**state.creatures, TROLL: troll.model_copy(update={"hp": troll.hp - troll_wound})}}
    )
    steps: list[Step] = []

    async def emit(step: Step) -> None:
        steps.append(step)

    final = await run_session(state, dict.fromkeys(state.creatures, BasicPolicy()), emit)
    return final, steps


@pytest.mark.asyncio
@pytest.mark.parametrize("seed", [1, 2, 3, 4, 5])
async def test_briar_hollow_heroes_win(content: ContentDB, seed: int) -> None:
    final, _ = await _play(content, seed)
    assert final.outcome is not None
    assert (final.outcome.result, final.outcome.winner) == ("victory", "heroes")
    assert final.round > MIN_ROUNDS


@pytest.mark.asyncio
async def test_briar_hollow_replays_exactly(content: ContentDB) -> None:
    final, _ = await _play(content, 1)
    assert load_game(save_game(final), content).model_dump() == final.model_dump()


def _troll_regeneration(steps: list[Step]) -> list[tuple[Step, list[Event]]]:
    return [
        (step, [event for event in step.events if isinstance(event, Healed) and event.target == TROLL])
        for step in steps
    ]


@pytest.mark.asyncio
async def test_regeneration_is_reported_as_healing_only(content: ContentDB) -> None:
    _, steps = await _play(content, 1, troll_wound=WOUND)
    regenerations = [(step, healed) for step, healed in _troll_regeneration(steps) if healed]
    assert regenerations
    step, healed = regenerations[0]
    seen = party_events(step.before, step.after, "heroes", healed)
    assert seen == [event.model_copy(update={"rolled": None}) for event in healed]  # foreign roll is redacted

    start, _ = new_game(content, "briar_hollow", 1)
    hidden_troll = start.creatures[TROLL].model_copy(update={"position": HIDDEN_CELL})
    hidden = start.model_copy(update={"creatures": {**start.creatures, TROLL: hidden_troll}})
    assert party_events(start, start, "heroes", healed) != []
    assert party_events(hidden, hidden, "heroes", healed) == []
