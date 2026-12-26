import asyncio
from unittest.mock import AsyncMock

import pytest

from dnd.agents import HumanController, NotYourTurn
from dnd.engine.choices import Choice, PendingChoice, SimpleChoice, SimpleOption

END_TURN = SimpleChoice(type="end_turn")


def _pending(kind: str = "turn") -> PendingChoice:
    return PendingChoice.model_validate(
        {"actor": "hero", "kind": kind, "options": [SimpleOption(type="end_turn", label="End turn")]}
    )


async def _let_tasks_run() -> None:
    await asyncio.sleep(0)


async def _start(controller: HumanController, pending: PendingChoice) -> asyncio.Task[Choice]:
    task = asyncio.create_task(controller.choose(None, pending))  # type: ignore[arg-type]
    await _let_tasks_run()
    return task


@pytest.mark.asyncio
async def test_choose_waits_for_submit() -> None:
    on_prompt = AsyncMock()
    controller = HumanController(on_prompt)
    pending = _pending()
    task = await _start(controller, pending)
    assert not task.done()
    on_prompt.assert_awaited_once_with(pending)
    assert controller.current_prompt == pending
    controller.submit(END_TURN)
    assert await task == END_TURN


def test_submit_without_prompt_raises() -> None:
    with pytest.raises(NotYourTurn):
        HumanController(AsyncMock()).submit(END_TURN)


@pytest.mark.asyncio
async def test_double_submit_raises() -> None:
    controller = HumanController(AsyncMock())
    task = await _start(controller, _pending())
    controller.submit(END_TURN)
    with pytest.raises(NotYourTurn):
        controller.submit(END_TURN)
    await task


@pytest.mark.asyncio
async def test_current_prompt_clears_after_submit() -> None:
    controller = HumanController(AsyncMock())
    task = await _start(controller, _pending())
    controller.submit(END_TURN)
    await task
    assert controller.current_prompt is None


@pytest.mark.asyncio
async def test_reaction_prompt_is_forwarded() -> None:
    on_prompt = AsyncMock()
    controller = HumanController(on_prompt)
    pending = _pending("reaction")
    task = await _start(controller, pending)
    on_prompt.assert_awaited_once_with(pending)
    controller.submit(END_TURN)
    await task


@pytest.mark.asyncio
async def test_prompt_is_visible_while_on_prompt_runs() -> None:
    seen: list[PendingChoice | None] = []
    controller: HumanController

    async def on_prompt(pending: PendingChoice) -> None:
        seen.append(controller.current_prompt)

    controller = HumanController(on_prompt)
    pending = _pending()
    task = await _start(controller, pending)
    assert seen == [pending]
    controller.submit(END_TURN)
    await task


@pytest.mark.asyncio
async def test_cancelled_choose_clears_prompt() -> None:
    controller = HumanController(AsyncMock())
    task = await _start(controller, _pending())
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert controller.current_prompt is None
    with pytest.raises(NotYourTurn):
        controller.submit(END_TURN)


@pytest.mark.asyncio
async def test_second_prompt_after_submit_is_fresh() -> None:
    controller = HumanController(AsyncMock())
    first = await _start(controller, _pending())
    controller.submit(END_TURN)
    await first
    second = await _start(controller, _pending())
    assert controller.current_prompt is not None
    controller.submit(SimpleChoice(type="dodge"))
    assert await second == SimpleChoice(type="dodge")
