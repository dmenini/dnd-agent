"""Turn typed player text into a legal choice or a clarifying question."""

import asyncio
import logging
import re
from typing import Final, Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field

from dnd.agents.candidates import candidate_cells
from dnd.content import Cell
from dnd.engine.choices import (
    AttackChoice,
    AttackOption,
    Choice,
    MoveChoice,
    MoveOption,
    OpportunityAttackChoice,
    OpportunityAttackOption,
    Option,
    PendingChoice,
    SimpleChoice,
    SimpleOption,
    UseChoice,
    UseOption,
)
from dnd.engine.geometry import distance_ft
from dnd.engine.view import CreatureView, PartyView

_LOG = logging.getLogger(__name__)
MAX_QUESTION_CHARS: Final = 200
MAX_ANSWERS: Final = 4
_FALLBACK_ANSWERS: Final = 3
_DEFAULT_QUESTION: Final = "I did not understand that. What do you want to do?"
_ATTACK_VERBS: Final = frozenset({"attack", "hit", "strike", "shoot"})
_MOVE_VERBS: Final = frozenset({"move", "go", "walk", "run", "step", "approach"})
_COMPOUND_QUESTION: Final = "That is more than one action. What do you want to do first?"
_STOP_WORDS: Final = frozenset({"with", "the", "a", "an", "of", "against", "up", "to", "on"})


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Answer(_Model):
    label: str
    choice: Choice


class Question(_Model):
    text: str = Field(max_length=MAX_QUESTION_CHARS)
    answers: list[Answer] = Field(min_length=1, max_length=MAX_ANSWERS)


class Matched(_Model):
    kind: Literal["matched"] = "matched"
    choice: Choice


class Ask(_Model):
    kind: Literal["ask"] = "ask"
    question: Question


Resolution = Matched | Ask


class TextResolver(Protocol):
    async def resolve(self, view: PartyView, pending: PendingChoice, text: str) -> Resolution: ...


class ResolverError(RuntimeError):
    """The text resolver could not produce a resolution."""


class NoOptionsError(ValueError):
    """The pending choice offers no option to ask about."""


class FallbackResolver:
    """Use the primary resolver; on any failure or timeout use the fallback. Fallback errors propagate."""

    def __init__(self, primary: TextResolver, fallback: TextResolver, timeout_s: float = 8.0) -> None:
        self._primary = primary
        self._fallback = fallback
        self._timeout_s = timeout_s

    async def resolve(self, view: PartyView, pending: PendingChoice, text: str) -> Resolution:
        try:
            async with asyncio.timeout(self._timeout_s):
                return await self._primary.resolve(view, pending, text)
        except Exception as exc:  # noqa: BLE001 - the primary is an external service: any failure means fall back
            _LOG.warning("text resolver failed, using the fallback: %r", exc)
        return await self._fallback.resolve(view, pending, text)


def _allows(option: Option, choice: Choice) -> bool:
    match choice, option:
        case MoveChoice(), MoveOption():
            return f"{choice.to[0]},{choice.to[1]}" in option.reachable
        case SimpleChoice(), SimpleOption():
            return option.type == choice.type
        case AttackChoice(), AttackOption():
            return option.attack == choice.attack and choice.target in option.targets
        case UseChoice(), UseOption():
            return option.action == choice.action and choice.target in option.targets
        case OpportunityAttackChoice(), OpportunityAttackOption():
            return option.attack == choice.attack and option.target == choice.target
    return False


def choice_in_options(pending: PendingChoice, choice: Choice) -> bool:
    """Same rules as the engine's validation; a move is legal when its cell is reachable."""
    return any(_allows(option, choice) for option in pending.options)


def _names(view: PartyView) -> dict[str, str]:
    return {creature.id: creature.name for creature in view.creatures}


def _option_pairs(option: Option) -> list[tuple[str, Choice]]:
    """The (target id, choice) pairs an attack, use or opportunity attack option offers."""
    match option:
        case AttackOption():
            return [(target, AttackChoice(attack=option.attack, target=target)) for target in option.targets]
        case UseOption():
            return [(target, UseChoice(action=option.action, target=target)) for target in option.targets]
        case OpportunityAttackOption():
            return [(option.target, OpportunityAttackChoice(attack=option.attack, target=option.target))]
    return []


def _target_answers(
    options: list[Option], names: dict[str, str], limit: int, only: set[str] | None = None
) -> list[Answer]:
    """One answer per target of the given options, in option order; only targets in `only` when given."""
    answers: list[Answer] = []
    seen: set[str] = set()
    for option in options:
        for target, choice in _option_pairs(option):
            if only is not None and target not in only:
                continue
            label = f"{option.label}: {names.get(target, target)}"
            if label not in seen and len(answers) < limit:
                seen.add(label)
                answers.append(Answer(label=label, choice=choice))
    return answers


def _first_move(pending: PendingChoice) -> Answer | None:
    for option in pending.options:
        if isinstance(option, MoveOption) and option.reachable:
            key = min(option.reachable, key=lambda cell: (option.reachable[cell], cell))
            x, y = (int(part) for part in key.split(","))
            return Answer(label=f"{option.label}: {x},{y}", choice=MoveChoice(to=(x, y)))
    return None


def fallback_question(view: PartyView, pending: PendingChoice, text: str = _DEFAULT_QUESTION) -> Ask:
    """Up to three concrete answers from the first options; moves only when nothing else exists.

    Raises NoOptionsError when the pending choice offers nothing to answer with.
    """
    names = _names(view)
    answers: list[Answer] = []
    for option in pending.options:
        room = _FALLBACK_ANSWERS - len(answers)
        if room <= 0:
            break
        if isinstance(option, SimpleOption):
            answers.append(Answer(label=option.label, choice=SimpleChoice(type=option.type)))
        else:
            answers.extend(_target_answers([option], names, room))
    if not answers and (move := _first_move(pending)) is not None:
        answers.append(move)
    if not answers:
        msg = "The pending choice has no option to ask about"
        raise NoOptionsError(msg)
    return Ask(question=Question(text=text, answers=answers))


def _words(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", text.lower()))


def _contains_phrase(text: str, phrase: str) -> bool:
    return re.search(rf"(?<![a-z0-9]){re.escape(phrase)}(?![a-z0-9])", text) is not None


_FILLER: Final = r"(?:\s+(?:my|the|a|our|this))*"
_NEGATION: Final = (
    r"(?:don t|dont|do not|never|not|no|can t|cant|cannot|won t|wont)\s+"
    r"(?:(?:just|want to|wanna|going to|gonna|to)\s+)*"
)


def _phrase_matches(text: str, phrase: str) -> bool:
    """True when `phrase` is in the normalised `text`, with filler words allowed and no negation before it."""
    body = rf"{_FILLER}\s+".join(re.escape(word) for word in phrase.split())
    pattern = rf"(?<![a-z0-9])(?P<negation>{_NEGATION})?{body}(?![a-z0-9])"
    return any(match.group("negation") is None for match in re.finditer(pattern, text))


def _verb_used(text: str, verbs: frozenset[str]) -> bool:
    """True when one of `verbs` is in the normalised `text` with no negation before it."""
    return any(_phrase_matches(text, verb) for verb in verbs)


def _simple_matches(option: SimpleOption, text: str) -> bool:
    phrases = {option.label.lower(), option.type.replace("_", " ")}
    return any(_phrase_matches(text, phrase) for phrase in phrases)


def _base_name(name: str) -> str:
    return re.sub(r"\s+\d+$", "", name.lower())


def _mentioned(view: PartyView, text: str) -> list[CreatureView]:
    """Creatures named in the text: by full name ("wolf 2"), else by name without number ("wolf")."""
    lowered = " ".join(re.findall(r"[a-z0-9]+", text.lower()))
    living = [creature for creature in view.creatures if not creature.dead]
    exact = [creature for creature in living if _contains_phrase(lowered, creature.name.lower())]
    if exact:
        return exact
    return [creature for creature in living if _contains_phrase(lowered, _base_name(creature.name))]


def _named_in(option: UseOption, tokens: set[str]) -> bool:
    keywords = _words(option.label) - _STOP_WORDS
    return bool(keywords) and keywords <= tokens


def _nearest_cell(view: PartyView, pending: PendingChoice, option: MoveOption, target: CreatureView) -> Cell | None:
    tag = f"adjacent to {target.id}"
    adjacent = [
        candidate
        for candidate in candidate_cells(view, pending, pending.actor)
        if tag in candidate.tags and candidate.feet
    ]
    if adjacent:
        return min(adjacent, key=lambda candidate: (candidate.feet, candidate.cell[1], candidate.cell[0])).cell
    actor = next((creature for creature in view.creatures if creature.id == pending.actor), None)
    if actor is None:
        return None
    cells = {(int(key.split(",")[0]), int(key.split(",")[1])): feet for key, feet in option.reachable.items()}
    cells.pop(actor.position, None)
    if not cells:
        return None
    return min(cells, key=lambda cell: (distance_ft(cell, target.position), cells[cell], cell[1], cell[0]))


class KeywordTextResolver:
    """Match verbs and creature names by keyword. Anything unclear becomes a question."""

    async def resolve(self, view: PartyView, pending: PendingChoice, text: str) -> Resolution:
        tokens = _words(text)
        mentioned = _mentioned(view, text)

        phrase_text = " ".join(re.findall(r"[a-z0-9]+", text.lower()))
        simple = [
            option
            for option in pending.options
            if isinstance(option, SimpleOption) and _simple_matches(option, phrase_text)
        ]
        targeted = self._targeted(view, pending, tokens, phrase_text, mentioned)
        other_verbs = targeted is not None or bool(tokens & _MOVE_VERBS) or bool(tokens & _ATTACK_VERBS)
        if len(simple) == 1 and not other_verbs:
            return Matched(choice=SimpleChoice(type=simple[0].type))
        if simple:
            return fallback_question(view, pending, _COMPOUND_QUESTION)
        if targeted is not None:
            return targeted

        move = next((option for option in pending.options if isinstance(option, MoveOption)), None)
        if move is not None and _verb_used(phrase_text, _MOVE_VERBS) and len(mentioned) == 1:
            cell = _nearest_cell(view, pending, move, mentioned[0])
            if cell is not None:
                return Matched(choice=MoveChoice(to=cell))
        return fallback_question(view, pending)

    @staticmethod
    def _targeted(
        view: PartyView, pending: PendingChoice, tokens: set[str], phrase_text: str, mentioned: list[CreatureView]
    ) -> Resolution | None:
        usable: list[Option] = [
            option
            for option in pending.options
            if (isinstance(option, AttackOption | OpportunityAttackOption) and _verb_used(phrase_text, _ATTACK_VERBS))
            or (isinstance(option, UseOption) and _named_in(option, tokens))
        ]
        if not usable:
            return None
        pairs = [pair for option in usable for pair in _option_pairs(option)]
        mentioned_ids = {creature.id for creature in mentioned}
        named = [pair for pair in pairs if pair[0] in mentioned_ids]
        if mentioned and not named:
            who = ", ".join(creature.name for creature in mentioned)
            text = f"You cannot do that to {who} now. What do you want to do?"
            return fallback_question(view, pending, text[:MAX_QUESTION_CHARS])
        pool = named or pairs
        if len({target for target, _ in pool}) == 1:
            best = next((pair for pair in pool if _weapon_named(pair[1], tokens)), pool[0])
            return Matched(choice=best[1])
        answers = _target_answers(usable, _names(view), MAX_ANSWERS, mentioned_ids if named else None)
        if not answers:
            return None
        return Ask(question=Question(text="Which target do you mean?", answers=answers))


def _weapon_named(choice: Choice, tokens: set[str]) -> bool:
    identifier = choice.attack if isinstance(choice, AttackChoice | OpportunityAttackChoice) else ""
    return bool(identifier) and bool(set(identifier.split("_")) & tokens)
