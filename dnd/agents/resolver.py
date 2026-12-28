"""Turn typed player text into a legal choice or a clarifying question."""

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

MAX_QUESTION_CHARS: Final = 200
MAX_ANSWERS: Final = 4
_FALLBACK_ANSWERS: Final = 3
_DEFAULT_QUESTION: Final = "I did not understand that. What do you want to do?"
_ATTACK_VERBS: Final = frozenset({"attack", "hit", "strike", "shoot"})
_MOVE_VERBS: Final = frozenset({"move", "go", "walk", "run", "step", "approach"})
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


def _target_answers(pending: PendingChoice, names: dict[str, str], limit: int) -> list[Answer]:
    """One answer per target of attack and use options, in option order."""
    answers: list[Answer] = []
    seen: set[str] = set()
    for option in pending.options:
        pairs: list[tuple[str, Choice]]
        if isinstance(option, AttackOption):
            pairs = [(target, AttackChoice(attack=option.attack, target=target)) for target in option.targets]
        elif isinstance(option, UseOption):
            pairs = [(target, UseChoice(action=option.action, target=target)) for target in option.targets]
        else:
            continue
        for target, choice in pairs:
            label = f"{option.label}: {names.get(target, target)}"
            if label not in seen and len(answers) < limit:
                seen.add(label)
                answers.append(Answer(label=label, choice=choice))
    return answers


def fallback_question(view: PartyView, pending: PendingChoice, text: str = _DEFAULT_QUESTION) -> Ask:
    """Up to three concrete answers from the first options. Move options are skipped."""
    names = _names(view)
    answers: list[Answer] = []
    for option in pending.options:
        if len(answers) >= _FALLBACK_ANSWERS:
            break
        room = _FALLBACK_ANSWERS - len(answers)
        match option:
            case AttackOption() | UseOption():
                single = PendingChoice(actor=pending.actor, kind=pending.kind, options=[option])
                answers.extend(_target_answers(single, names, room))
            case SimpleOption():
                answers.append(Answer(label=option.label, choice=SimpleChoice(type=option.type)))
            case OpportunityAttackOption():
                choice = OpportunityAttackChoice(attack=option.attack, target=option.target)
                answers.append(Answer(label=option.label, choice=choice))
            case _:
                continue
    return Ask(question=Question(text=text, answers=answers))


def _words(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", text.lower()))


def _contains_phrase(text: str, phrase: str) -> bool:
    return re.search(rf"(?<![a-z0-9]){re.escape(phrase)}(?![a-z0-9])", text) is not None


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


def _keywords(option: SimpleOption | UseOption) -> set[str]:
    if isinstance(option, SimpleOption):
        return set(option.type.split("_"))
    return _words(option.label) - _STOP_WORDS


def _nearest_cell(view: PartyView, pending: PendingChoice, option: MoveOption, target: CreatureView) -> Cell | None:
    tag = f"adjacent to {target.id}"
    adjacent = [
        candidate
        for candidate in candidate_cells(view, pending, pending.actor)
        if tag in candidate.tags and candidate.feet
    ]
    if adjacent:
        return min(adjacent, key=lambda candidate: (candidate.feet, candidate.cell[1], candidate.cell[0])).cell
    actor = next(creature for creature in view.creatures if creature.id == pending.actor)
    cells = {(int(key.split(",")[0]), int(key.split(",")[1])): feet for key, feet in option.reachable.items()}
    cells.pop(actor.position, None)
    if not cells:
        return None
    return min(cells, key=lambda cell: (distance_ft(cell, target.position), cells[cell], cell[1], cell[0]))


class KeywordTextResolver:
    """Match verbs and creature names by keyword. Anything unclear becomes a question."""

    async def resolve(self, view: PartyView, pending: PendingChoice, text: str) -> Resolution:
        tokens = _words(text)
        names = _names(view)
        mentioned = _mentioned(view, text)

        for option in pending.options:
            if isinstance(option, SimpleOption) and _keywords(option) <= tokens:
                return Matched(choice=SimpleChoice(type=option.type))

        targeted = self._targeted(pending, tokens, names, mentioned)
        if targeted is not None:
            return targeted

        move = next((option for option in pending.options if isinstance(option, MoveOption)), None)
        if move is not None and tokens & _MOVE_VERBS and len(mentioned) == 1:
            cell = _nearest_cell(view, pending, move, mentioned[0])
            if cell is not None:
                return Matched(choice=MoveChoice(to=cell))
        return fallback_question(view, pending)

    @staticmethod
    def _targeted(
        pending: PendingChoice, tokens: set[str], names: dict[str, str], mentioned: list[CreatureView]
    ) -> Resolution | None:
        usable: list[Option] = [
            option
            for option in pending.options
            if (isinstance(option, AttackOption | OpportunityAttackOption) and tokens & _ATTACK_VERBS)
            or (isinstance(option, UseOption) and _keywords(option) <= tokens)
        ]
        if not usable:
            return None
        narrowed = PendingChoice(actor=pending.actor, kind=pending.kind, options=usable)
        pairs: list[tuple[str, Choice]] = []
        for option in usable:
            if isinstance(option, OpportunityAttackOption):
                pairs.append((option.target, OpportunityAttackChoice(attack=option.attack, target=option.target)))
            elif isinstance(option, AttackOption):
                pairs.extend((target, AttackChoice(attack=option.attack, target=target)) for target in option.targets)
            elif isinstance(option, UseOption):
                pairs.extend((target, UseChoice(action=option.action, target=target)) for target in option.targets)
        mentioned_ids = {creature.id for creature in mentioned}
        named = [pair for pair in pairs if pair[0] in mentioned_ids]
        pool = named or pairs
        if len({target for target, _ in pool}) == 1:
            attack_word = next(
                (pair for pair in pool if _weapon_named(pair[1], tokens)),
                pool[0],
            )
            return Matched(choice=attack_word[1])
        answers = _target_answers(narrowed, names, MAX_ANSWERS)
        if named:
            answers = [answer for answer in answers if _target_of(answer.choice) in mentioned_ids]
        if not answers:
            return None
        return Ask(question=Question(text="Which target do you mean?", answers=answers))


def _target_of(choice: Choice) -> str | None:
    return choice.target if isinstance(choice, AttackChoice | UseChoice | OpportunityAttackChoice) else None


def _weapon_named(choice: Choice, tokens: set[str]) -> bool:
    identifier = choice.attack if isinstance(choice, AttackChoice | OpportunityAttackChoice) else ""
    return bool(identifier) and bool(set(identifier.split("_")) & tokens)
