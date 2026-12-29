"""Plain-text dev client: `uv run python -m dnd.server.client` (server: `--npc basic`)."""

import argparse
import asyncio
from collections.abc import Callable

from pydantic import TypeAdapter
from websockets.asyncio.client import ClientConnection, connect

from dnd.agents import describe_event
from dnd.agents.dm.creation_tools import render_step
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
    Option,
    PendingChoice,
    SimpleOption,
    SummonAttackChoice,
    SummonAttackOption,
    SummonMoveChoice,
    SummonMoveOption,
    UseChoice,
    UseOption,
    simple_choice_for,
)
from dnd.engine.creation import Answer
from dnd.engine.events import Event, TurnStarted
from dnd.server.creation import CreationView
from dnd.server.protocol import (
    CampaignLoaded,
    CampaignSaved,
    ChatStatus,
    Choose,
    ClientMessage,
    CreationAnswerMessage,
    CreationBack,
    CreationConfirm,
    CreationReply,
    CreationSay,
    CreationStart,
    CreationState,
    EntryMessage,
    Error,
    Events,
    EventsEntry,
    HeroAdded,
    Join,
    Joined,
    Log,
    LogEntry,
    MovePreviewMessage,
    Narration,
    NarrationEntry,
    NewGame,
    NpcPlan,
    Prompt,
    QuestionEntry,
    Saved,
    SayEntry,
    ServerMessage,
    SetView,
    Snapshot,
)

DEFAULT_URL = "ws://127.0.0.1:8000/ws"
_SERVER_MESSAGE_ADAPTER: TypeAdapter[ServerMessage] = TypeAdapter(ServerMessage)


def _target_names(targets: list[str], names: dict[str, str]) -> str:
    return " ".join(f"{number}) {names.get(target, target)}" for number, target in enumerate(targets, start=1))


def option_lines(pending: PendingChoice, names: dict[str, str]) -> list[str]:
    lines = []
    for number, option in enumerate(pending.options, start=1):
        line = f"{number}. {option.label}"
        if isinstance(option, AttackOption | UseOption | CastOption):
            if option.targets:
                line += f" -> {_target_names(option.targets, names)}"
            if isinstance(option, CastOption) and option.cures:
                line += " cures: " + "; ".join(
                    f"{names.get(target, target)}: {', '.join(found)}" for target, found in option.cures.items()
                )
            if isinstance(option, CastOption) and option.slots:
                line += f" (answer: [slot level]{' target numbers' if option.targets else ''}; slots {option.slots})"
        elif isinstance(option, AimOption):
            line += (
                f" (spell {option.spell}, slot {option.slot}, {len(option.aims) or len(option.cells)} aims, "
                f"sculpt up to {option.sculpt_max}; answer: x,y [id,id])"
            )
        elif isinstance(option, OpportunityAttackOption):
            line += f" -> {names.get(option.target, option.target)}"
        elif isinstance(option, MoveOption):
            line += " (answer: x,y [x,y ...], last cell is the destination)"
        lines.append(line)
    return lines


def _pick_target(targets: list[str], answer: str) -> str:
    text = answer.strip()
    if not text and len(targets) == 1:
        return targets[0]
    try:
        number = int(text)
    except ValueError:
        msg = f"enter a target number from 1 to {len(targets)}"
        raise ValueError(msg) from None
    if not 1 <= number <= len(targets):
        msg = f"target number must be from 1 to {len(targets)}"
        raise ValueError(msg)
    return targets[number - 1]


def _build_attack(option: AttackOption, answer: str) -> AttackChoice:
    """An attack answer is a target number."""
    return AttackChoice(
        attack=option.attack,
        target=_pick_target(option.targets, answer),
        bonus=option.cost == "bonus_action",
    )


def _parse_cell(text: str) -> Cell:
    try:
        x_text, y_text = text.split(",")
        return int(x_text), int(y_text)
    except ValueError:
        msg = f"bad cell {text!r}, use x,y"
        raise ValueError(msg) from None


def _build_cast(option: CastOption, answer: str) -> CastChoice:
    parts = answer.split()
    condition = None
    if option.cures and parts and not parts[-1].isdigit():
        condition = parts.pop()  # the last word names the condition to remove
    slot = None
    if option.slots:
        slot = min(option.slots)  # Enter alone takes the lowest slot
        if parts:
            try:
                slot = int(parts.pop(0))
            except ValueError:
                msg = "the first answer is the slot level"
                raise ValueError(msg) from None
    if option.target not in {"creature", "creatures"}:
        return CastChoice(spell=option.spell, slot=slot, condition=condition)
    if not parts and len(option.targets) != 1:
        msg = "enter target numbers"
        raise ValueError(msg)
    targets = [_pick_target(option.targets, part) for part in parts] or [option.targets[0]]
    return CastChoice(spell=option.spell, slot=slot, targets=targets, condition=condition)


def _build_aim(answer: str) -> AimChoice:
    parts = answer.split()
    if not parts or len(parts) > 2:  # noqa: PLR2004
        msg = "enter x,y and optionally the ids to protect, like 5,4 aria,bram"
        raise ValueError(msg)
    sculpt = [creature for creature in parts[1].split(",") if creature] if len(parts) == 2 else []  # noqa: PLR2004
    return AimChoice(at=_parse_cell(parts[0]), sculpt=sculpt)


def _parse_cells(answer: str) -> list[Cell]:
    cells = [_parse_cell(part) for part in answer.split()]
    if not cells:
        msg = "enter x,y"
        raise ValueError(msg)
    return cells


def _build_summon_command(
    option: SummonMoveOption | SummonAttackOption, answer: str
) -> SummonMoveChoice | SummonAttackChoice:
    """A summon move answer is cells like a move; a summon attack answer is a target number."""
    if isinstance(option, SummonMoveOption):
        cells = _parse_cells(answer)
        return SummonMoveChoice(summon=option.summon, to=cells[-1], via=cells[:-1])
    return SummonAttackChoice(summon=option.summon, target=_pick_target(option.targets, answer), attack=option.attack)


def build_choice(option: Option, answer: str) -> Choice:  # noqa: PLR0911
    """Turn the player's answer for one option into a choice. Raises `ValueError` for bad input."""
    match option:
        case AttackOption():
            return _build_attack(option, answer)
        case UseOption():
            return UseChoice(action=option.action, target=_pick_target(option.targets, answer))
        case OpportunityAttackOption():
            return OpportunityAttackChoice(attack=option.attack, target=_pick_target([option.target], answer))
        case MoveOption():
            cells = _parse_cells(answer)
            return MoveChoice(to=cells[-1], via=cells[:-1])
        case SummonMoveOption() | SummonAttackOption():
            return _build_summon_command(option, answer)
        case CastOption():
            return _build_cast(option, answer)
        case AimOption():
            return _build_aim(answer)
        case SimpleOption():
            if answer.strip():
                msg = "this option needs no answer"
                raise ValueError(msg)
            return simple_choice_for(option)


def _event_lines(events: list[Event], names: dict[str, str]) -> list[str]:
    lines = []
    for event in events:
        if isinstance(event, TurnStarted):
            lines.append(f"== Round {event.round}: {names.get(event.actor, event.actor)}'s turn ==")
        elif (line := describe_event(names, event)) is not None:
            lines.append(line)
    return lines


def _entry_lines(entry: LogEntry, names: dict[str, str]) -> list[str]:
    match entry:
        case EventsEntry():
            return _event_lines(entry.events, names)
        case NarrationEntry():
            return [f"  » {entry.text}"]
        case SayEntry():
            return [f"  you: {entry.text}{' (not your turn yet)' if entry.ignored else ''}"]
        case QuestionEntry():
            return [f"  ? {entry.question.text}", *(f"    - {answer.label}" for answer in entry.question.answers)]


def _creation_lines(message: CreationState) -> list[str]:
    lines = render_step(message.view.step).splitlines()
    if message.view.recommended is not None:
        lines.append(
            "recommended: " + ", ".join(f"{ability} {value}" for ability, value in message.view.recommended.items())
        )
    return lines


def render_message(message: ServerMessage, names: dict[str, str]) -> list[str]:  # noqa: C901, PLR0911, PLR0912
    """Lines to print for one server message."""
    match message:
        case Events():
            return _event_lines(message.events, names)
        case Log():
            return [line for entry in message.entries for line in _entry_lines(entry, names)]
        case Narration():
            return [f"  » {message.text}"]
        case EntryMessage():
            return _entry_lines(message.entry, names)
        case ChatStatus():
            return []
        case Error():
            return [f"! {message.code}: {message.message}"]
        case Joined():
            return [f"game {message.game_id}"]
        case Snapshot():
            heroes = ", ".join(
                f"{creature.name} {creature.details.hp}/{creature.details.max_hp}"
                for creature in message.view.creatures
                if creature.details is not None
            )
            concentrating = [
                f"{creature.name} concentrates on {creature.details.concentration.spell}"
                for creature in message.view.creatures
                if creature.details is not None and creature.details.concentration is not None
            ]
            return [f"[round {message.view.round}] {heroes}" + "".join(f"; {text}" for text in concentrating)]
        case Prompt():
            name = names.get(message.pending.actor, message.pending.actor)
            return [f"{name}:", *option_lines(message.pending, names)]
        case Saved():
            return ["saved"]
        case MovePreviewMessage():
            return [f"move preview: {len(message.path)} cells, {message.feet} ft"]
        case NpcPlan():
            name = names.get(message.actor, message.actor)
            return [f"  plan {name} ({message.latency_s:.1f}s): {message.plan.narration}"]
        case CreationState():
            return _creation_lines(message)
        case CreationReply():
            return [f"  DM: {message.text}"]
        case HeroAdded():
            return [f"+ {message.hero.definition.name} joined campaign {message.campaign_id}"]
        case CampaignSaved():
            count = len(message.campaign.heroes)
            return [f"campaign {message.campaign_id} saved ({count} hero{'' if count == 1 else 'es'})"]
        case CampaignLoaded():
            return [f"campaign {message.campaign_id} loaded"]


def creation_message(view: CreationView, line: str) -> ClientMessage | None:
    """The message for a line typed in the creation mode: numbers answer the step, other text goes to the DM.

    `back` goes one step back and `r` takes the recommended scores. A blank line sends nothing.
    """
    text = line.strip()
    if not text:
        return None
    step = view.step
    if text == "back":
        return CreationBack()
    if step.kind == "abilities" and text == "r" and view.recommended is not None:
        return CreationAnswerMessage(answer=Answer(kind="abilities", abilities=view.recommended))
    numbers = text.replace(",", " ").split()
    if all(number.isdigit() for number in numbers):
        if step.kind == "review":
            return CreationConfirm()
        picks = [int(number) for number in numbers]
        if all(1 <= pick <= len(step.options) for pick in picks):
            ids = tuple(step.options[pick - 1].id for pick in picks)
            return CreationAnswerMessage(answer=Answer(kind=step.kind, picks=ids, feature_id=step.feature_id))
    return CreationSay(text=text)


async def _create_hero(url: str, campaign: str | None) -> None:
    """The `--create` mode: print each step, read a line, send it, until the player quits."""
    async with connect(url) as socket:
        await socket.send(CreationStart(campaign_id=campaign).model_dump_json())
        view: CreationView | None = None
        async for raw in socket:
            message = _SERVER_MESSAGE_ADAPTER.validate_json(raw)
            for line in render_message(message, {}):
                print(line)
            if isinstance(message, CreationState):
                view = message.view
            elif view is None:
                continue
            if not isinstance(message, CreationState | Error):
                continue
            while (reply := creation_message(view, await asyncio.to_thread(input, "> "))) is None:
                pass
            await socket.send(reply.model_dump_json())


async def _ask_choice(pending: PendingChoice, read: Callable[[str], str]) -> Choice:
    while True:
        text = await asyncio.to_thread(read, "> option: ")
        if not text.strip().isdigit() or not 1 <= int(text) <= len(pending.options):
            print("! enter an option number")
            continue
        option = pending.options[int(text) - 1]
        needs_answer = (
            isinstance(option, MoveOption | AimOption)
            or (isinstance(option, AttackOption | UseOption) and len(option.targets) > 1)
            or (isinstance(option, CastOption) and (bool(option.slots) or option.target in {"creature", "creatures"}))
        )
        answer = await asyncio.to_thread(read, "> answer: ") if needs_answer else ""
        try:
            return build_choice(option, answer)
        except ValueError as exc:
            print(f"! {exc}")


async def main() -> None:  # noqa: C901
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default=DEFAULT_URL)
    parser.add_argument("--game", help="join this game id instead of starting a new game")
    parser.add_argument("--seed", type=int)
    parser.add_argument("--encounter", help="encounter id for a new game, such as wolf_pack")
    parser.add_argument("--dm", action="store_true", help="switch this game to the DM view after joining")
    parser.add_argument("--create", action="store_true", help="make heroes with the DM instead of playing a game")
    parser.add_argument("--campaign", help="with --create: add the heroes to this campaign id")
    args = parser.parse_args()
    if args.create:
        await _create_hero(args.url, args.campaign)
        return
    names: dict[str, str] = {}
    held: list[ServerMessage] = []  # messages before the first snapshot of the wanted view, which has the names
    async with connect(args.url) as socket:
        first = Join(game_id=args.game) if args.game else NewGame(encounter=args.encounter, seed=args.seed)
        await socket.send(first.model_dump_json())
        if args.dm:
            await socket.send(SetView(debug=True).model_dump_json())
        async for raw in socket:
            message = _SERVER_MESSAGE_ADAPTER.validate_json(raw)
            if isinstance(message, Error) and message.code == "dm_view_disabled":
                msg = f"! {message.message}: start the server with --allow-dm-view"
                raise SystemExit(msg)
            if not names:
                if not isinstance(message, Snapshot) or (args.dm and not message.view.debug):
                    if isinstance(message, Log):  # a later log replaces the earlier one, as after a view switch
                        held = [earlier for earlier in held if not isinstance(earlier, Log)]
                    if not isinstance(message, Snapshot):
                        held.append(message)
                    continue
                names = {creature.id: creature.name for creature in message.view.creatures}
                prompts = [earlier for earlier in held if isinstance(earlier, Prompt)]
                for earlier in [*(earlier for earlier in held if not isinstance(earlier, Prompt)), message, *prompts]:
                    await _show(earlier, names, socket)  # the log, then this snapshot, then the open prompt
                held.clear()
                continue
            if isinstance(message, Snapshot):
                names = {creature.id: creature.name for creature in message.view.creatures}
            await _show(message, names, socket)


async def _show(message: ServerMessage, names: dict[str, str], socket: ClientConnection) -> None:
    for line in render_message(message, names):
        print(line)
    if isinstance(message, Prompt):
        choice = await _ask_choice(message.pending, input)
        await socket.send(Choose(choice=choice, prompt_id=message.prompt_id).model_dump_json())


if __name__ == "__main__":
    asyncio.run(main())
