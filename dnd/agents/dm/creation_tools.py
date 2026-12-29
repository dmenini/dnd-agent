"""The creation tools of the DM agent: plain functions over a port. They return text and never raise."""

from collections.abc import Callable
from typing import Protocol

from pydantic import ValidationError

from dnd.agents.dm.events import EventKind, EventLog, render_events
from dnd.content import Ability
from dnd.engine.creation import Answer, CampaignError, IllegalAnswer, Step
from dnd.engine.heroes import Hero, HeroProfile

_NO_EVENTS = "No events."


class CreationPort(Protocol):
    """What the creation tools may do. The server session implements it over the step machine."""

    events: EventLog

    def view_text(self) -> str: ...

    def choose(self, answer: Answer) -> None: ...

    def back(self) -> None: ...

    def step(self) -> Step: ...

    def recommended_scores(self) -> dict[Ability, int] | None: ...

    def confirm(self) -> tuple[str, Hero]:
        """Add the finished hero to the campaign; returns the campaign id and the hero. Raises `IllegalAnswer`."""
        ...


def render_step(step: Step) -> str:
    """The step as text: its kind, what it needs and its options numbered from 1 (the order of the chips)."""
    lines = [f"Step: {step.kind}" + (f" ({step.feature_id})" if step.feature_id else "")]
    if step.kind == "abilities":
        lines.append(f"Assign each of {list(step.values)} to one ability once.")
    elif step.kind == "profile":
        lines.append("Needs a name. Icon, backstory, personality and alignment are optional.")
    elif step.kind == "review":
        lines.append("The hero is complete. Ask the player to confirm.")
    elif step.count > 1:
        lines.append(f"Pick {step.count} different options.")
    if step.kind != "abilities":
        lines.extend(
            f"{number}. {option.label}" + (f": {option.description}" if option.description else "")
            for number, option in enumerate(step.options, start=1)
        )
    return "\n".join(lines)


def _cannot(reason: object) -> str:
    return f"Cannot: {reason}"


def show_step(port: CreationPort) -> str:
    """Show the current creation step: what it needs, its options numbered from 1, and the hero built so far."""
    return port.view_text()


def answer_step(
    port: CreationPort,
    picks: list[int] | None = None,
    scores: dict[Ability, int] | None = None,
    name: str | None = None,
    icon: str | None = None,
    backstory: str | None = None,
    personality: str | None = None,
    alignment: str | None = None,
) -> str:
    """Answer the current creation step with the player's choice. The step decides which arguments it needs.

    Option numbers are 1-based and come from the current step, as show_step lists them. Do not reuse numbers from an
    earlier step. Do not use this on the review step: use confirm_hero there.

    Args:
        picks: Option numbers of the current step, 1-based. Give exactly as many as the step asks for.
        scores: Ability scores for the abilities step: one value for each ability, each array value used once.
        name: The hero's name. Needed on the profile step.
        icon: An optional icon for the hero, on the profile step.
        backstory: An optional backstory, on the profile step.
        personality: An optional personality, on the profile step.
        alignment: An optional alignment, on the profile step.
    """
    try:
        step = port.step()
        reply = _build_answer(
            step,
            picks,
            scores,
            HeroProfile(
                name=name or "",
                icon=icon or "",
                backstory=backstory or "",
                personality=personality or "",
                alignment=alignment or "",
            ),
        )
        port.choose(reply)
    except (IllegalAnswer, ValidationError) as error:
        return _cannot(error)
    return port.view_text()


def _build_answer(
    step: Step, picks: list[int] | None, scores: dict[Ability, int] | None, profile: HeroProfile
) -> Answer:
    if step.kind == "abilities":
        if scores is None:
            raise IllegalAnswer("this step needs `scores`: one value per ability")
        return Answer(kind="abilities", abilities=scores)
    if step.kind == "profile":
        return Answer(kind="profile", profile=profile)
    if step.kind == "review":
        raise IllegalAnswer("the hero is complete; use confirm_hero after the player agrees")
    if not picks:
        msg = f"this step needs {step.count} option number(s) in `picks`"
        raise IllegalAnswer(msg)
    if len(picks) != step.count:
        msg = f"this step needs {step.count} pick(s), got {len(picks)}"
        raise IllegalAnswer(msg)
    if len(set(picks)) != len(picks):
        raise IllegalAnswer("an option number appears twice")
    bad = [number for number in picks if not 1 <= number <= len(step.options)]
    if bad:
        msg = f"option number(s) {bad} do not exist; use 1 to {len(step.options)}"
        raise IllegalAnswer(msg)
    ids = tuple(step.options[number - 1].id for number in picks)
    return Answer(kind=step.kind, picks=ids, feature_id=step.feature_id)


def go_back(port: CreationPort) -> str:
    """Undo the last answer and return to the previous step. Not possible on the first step."""
    if port.step().kind == "class":
        return _cannot("there is nothing to go back to; no answer has been given yet")
    port.back()
    return port.view_text()


def suggest_scores(port: CreationPort) -> str:
    """Give the recommended ability scores for the chosen class. Works only on the abilities step."""
    scores = port.recommended_scores()
    if scores is None:
        return _cannot("this step has no recommended scores; they exist only on the abilities step")
    return "Recommended scores: " + ", ".join(f"{ability} {value}" for ability, value in scores.items())


def confirm_hero(port: CreationPort) -> str:
    """Add the finished hero to the party. Call it only after the player has seen the review and agreed to it."""
    try:
        _, hero = port.confirm()
    except (IllegalAnswer, CampaignError) as error:
        return _cannot(error)
    return f"{hero.definition.name} joined the party."


def load_events(port: CreationPort, since: int = 0, limit: int = 20, kind: EventKind | None = None) -> str:
    """Read older entries of the session log. Use it for things the conversation summary lost.

    Args:
        since: Index of the first entry to read; 0 is the oldest.
        limit: How many entries to read, from 1 to 50.
        kind: Only entries of this kind. Leave it out to read all kinds.
    """
    page = port.events.page(since=since, limit=limit, kind=kind)
    return render_events(page) if page else _NO_EVENTS


CREATION_TOOLS: dict[str, Callable[..., str]] = {
    "show_step": show_step,
    "answer_step": answer_step,
    "go_back": go_back,
    "suggest_scores": suggest_scores,
    "confirm_hero": confirm_hero,
    "load_events": load_events,
}
