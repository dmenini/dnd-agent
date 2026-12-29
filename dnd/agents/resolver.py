"""Turn typed player text into a legal choice or a clarifying question."""

import asyncio
import logging
import re
from typing import Final, Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field

from dnd.agents.candidates import candidate_cells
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
    SimpleChoice,
    SimpleOption,
    SummonAttackChoice,
    SummonAttackOption,
    SummonMoveOption,
    UseChoice,
    UseOption,
    pick_simple_option,
    simple_choice_for,
)
from dnd.engine.geometry import distance_ft
from dnd.engine.spells import is_offered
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
_CAST_WORDS: Final = frozenset({"cast", "casts", "spell", "spells", "cantrip"})
SPELL_QUESTION: Final = "Spells cannot be cast from typed text yet. Pick an answer below."
SUMMON_QUESTION: Final = "Commanding a summon is not supported from typed text yet. Pick an answer below."
_COMMAND_WORDS: Final = frozenset({"command", "commands", "order", "orders"})
AIM_QUESTION: Final = "Aiming a spell is not supported from typed text yet. Cancel the cast."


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
            return simple_choice_for(option) == choice
        case AttackChoice(), AttackOption():
            return (
                option.attack == choice.attack
                and choice.target in option.targets
                and option.cost == ("bonus_action" if choice.bonus else "action")
            )
        case UseChoice(), UseOption():
            return option.action == choice.action and choice.target in option.targets
        case OpportunityAttackChoice(), OpportunityAttackOption():
            return option.attack == choice.attack and option.target == choice.target
    return False


def _aim_allows(option: Option, choice: AimChoice) -> bool:
    # Sculpting needs the game state to check sight; the resolvers never build it, so refuse it here.
    key = f"{choice.at[0]},{choice.at[1]}"
    return isinstance(option, AimOption) and not choice.sculpt and (key in option.aims or key in option.cells)


def _summon_allows(option: Option, choice: SummonAttackChoice) -> bool:
    return (
        isinstance(option, SummonAttackOption)
        and option.summon == choice.summon
        and option.attack == choice.attack
        and choice.target in option.targets
    )


def choice_in_options(pending: PendingChoice, choice: Choice) -> bool:
    """Same rules as the engine's validation; a move is legal when its cell is reachable.

    An aim with sculpted creatures is never legal here: only the engine can check it.
    """
    if isinstance(choice, CastChoice):
        return is_offered(pending.options, pending.actor, choice)
    if isinstance(choice, AimChoice):
        return any(_aim_allows(option, choice) for option in pending.options)
    if isinstance(choice, SummonAttackChoice):
        return any(_summon_allows(option, choice) for option in pending.options)
    return any(_allows(option, choice) for option in pending.options)


def _names(view: PartyView) -> dict[str, str]:
    return {creature.id: creature.name for creature in view.creatures}


def _single_target_cast(option: CastOption, target: str) -> CastChoice | None:
    """`option` cast at `target` alone with the lowest slot; `None` when the cast needs an aim or no target."""
    if option.level > 0 and not option.slots:
        return None
    slot = min(option.slots) if option.level > 0 else None
    match option.target:
        case "creature":
            return CastChoice(spell=option.spell, slot=slot, targets=[target])
        case "creatures" if (count := option.count.get(slot or 0, 0)) > 0:
            return CastChoice(spell=option.spell, slot=slot, targets=[target] * count)
    return None


def _option_pairs(option: Option) -> list[tuple[str, Choice]]:
    """The (target id, choice) pairs an attack, use, opportunity attack or single-target cast option offers."""
    match option:
        case CastOption():
            casts = ((target, _single_target_cast(option, target)) for target in option.targets)
            return [(target, cast) for target, cast in casts if cast is not None]
        case AttackOption():
            bonus = option.cost == "bonus_action"
            return [
                (target, AttackChoice(attack=option.attack, target=target, bonus=bonus)) for target in option.targets
            ]
        case UseOption():
            return [(target, UseChoice(action=option.action, target=target)) for target in option.targets]
        case OpportunityAttackOption():
            return [(option.target, OpportunityAttackChoice(attack=option.attack, target=option.target))]
        case SummonAttackOption():
            return [
                (target, SummonAttackChoice(summon=option.summon, target=target, attack=option.attack))
                for target in option.targets
            ]
    return []


def target_answers(
    options: list[Option],
    names: dict[str, str],
    limit: int,
    only: set[str] | None = None,
    tokens: set[str] | None = None,
) -> list[Answer]:
    """One answer per target of the given options, in option order; only targets in `only` when given.

    `tokens` are the words of the typed text: they choose between action and bonus attacks.
    """
    answers: list[Answer] = []
    seen: set[str] = set()
    for option, target, choice in _text_triples(options, tokens or set()):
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
            answers.append(Answer(label=option.label, choice=simple_choice_for(option)))
        else:
            answers.extend(target_answers([option], names, room))
    if not answers and (move := _first_move(pending)) is not None:
        answers.append(move)
    if not answers:
        msg = "The pending choice has no option to ask about"
        raise NoOptionsError(msg)
    return Ask(question=Question(text=text, answers=answers))


def _words(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", text.lower()))


def _normalised(text: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", text.lower()))


def _spell_named(option: CastOption, text: str) -> bool:
    return _contains_phrase(text, option.spell.replace("_", " "))


def asks_about_spells(pending: PendingChoice, text: str) -> bool:
    """True on an aim step, or when the text names a cast word or an offered spell."""
    phrase_text = _normalised(text)
    return (
        pending.kind == "aim"
        or bool(_words(text) & _CAST_WORDS)
        or any(isinstance(option, CastOption) and _spell_named(option, phrase_text) for option in pending.options)
    )


def spell_question(view: PartyView, pending: PendingChoice, text: str = "") -> Ask:
    """A question instead of a cast or an aim: the resolvers do not build spell choices from text yet.

    The answers are single-target casts of the spells the text names (all offered spells when it names none),
    at the creatures it names, else the fallback answers. On an aim step they include the cancel option.
    Raises NoOptionsError when there is nothing to offer.
    """
    if pending.kind == "aim":
        return fallback_question(view, pending, AIM_QUESTION)
    phrase_text = _normalised(text)
    casts = [option for option in pending.options if isinstance(option, CastOption)]
    named: list[Option] = [option for option in casts if _spell_named(option, phrase_text)] or list(casts)
    mentioned = {creature.id for creature in _mentioned(view, text)}
    targets = {target for option in named for target, _ in _option_pairs(option)}
    answers = target_answers(named, _names(view), MAX_ANSWERS, mentioned if targets & mentioned else None)
    if not answers:
        return fallback_question(view, pending, SPELL_QUESTION)
    return Ask(question=Question(text=SPELL_QUESTION, answers=answers))


def asks_about_summons(view: PartyView, pending: PendingChoice, text: str) -> bool:
    """True when summons can be commanded and the text names one of them or uses a command word."""
    commanded = {
        option.summon for option in pending.options if isinstance(option, SummonAttackOption | SummonMoveOption)
    }
    if not commanded:
        return False
    phrase_text = _normalised(text)
    named = any(
        _contains_phrase(phrase_text, _normalised(creature.name))
        for creature in view.creatures
        if creature.id in commanded
    )
    return named or bool(_words(text) & _COMMAND_WORDS)


def summon_question(view: PartyView, pending: PendingChoice, text: str = "") -> Ask:
    """A question instead of a summon command: the resolvers do not build commands from text.

    The answers are attacks of the summons, at the creatures the text names (all targets when it names none),
    else the fallback answers. Raises NoOptionsError when there is nothing to offer.
    """
    attacks: list[Option] = [option for option in pending.options if isinstance(option, SummonAttackOption)]
    mentioned = {creature.id for creature in _mentioned(view, text)}
    targets = {target for option in attacks for target, _ in _option_pairs(option)}
    answers = target_answers(attacks, _names(view), MAX_ANSWERS, mentioned if targets & mentioned else None)
    if not answers:
        return fallback_question(view, pending, SUMMON_QUESTION)
    return Ask(question=Question(text=SUMMON_QUESTION, answers=answers))


def unsupported_question(view: PartyView, pending: PendingChoice, text: str) -> Ask | None:
    """The question for text about a spell or a summon command, which the resolvers never build; else `None`."""
    if asks_about_spells(pending, text):
        return spell_question(view, pending, text)
    if asks_about_summons(view, pending, text):
        return summon_question(view, pending, text)
    return None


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


_SIMPLE_SYNONYMS: dict[str, tuple[str, ...]] = {"hide": ("sneak", "duck", "conceal")}


def _one_per_type(options: list[SimpleOption], text: str) -> list[SimpleOption]:
    """One option per type: the bonus-action version when the text says "bonus", else the action version."""
    bonus = True if "bonus" in text else None
    picked = (
        pick_simple_option(options, simple_type, bonus=bonus) for simple_type in dict.fromkeys(o.type for o in options)
    )
    return [option for option in picked if option is not None]


def _simple_matches(option: SimpleOption, text: str) -> bool:
    phrases = {option.label.lower(), option.type.replace("_", " "), *_SIMPLE_SYNONYMS.get(option.type, ())}
    return any(_phrase_matches(text, phrase) for phrase in phrases)


def _base_name(name: str) -> str:
    return re.sub(r"\s+\d+$", "", name.lower())


def _mentioned(view: PartyView, text: str) -> list[CreatureView]:
    """Creatures named in the text: by full name ("wolf 2"), else by name without number ("wolf")."""
    lowered = _normalised(text)
    living = [creature for creature in view.creatures if not creature.dead]
    exact = [creature for creature in living if _contains_phrase(lowered, creature.name.lower())]
    if exact:
        return exact
    return [creature for creature in living if _contains_phrase(lowered, _base_name(creature.name))]


MIN_STEM_LENGTH: Final = 5  # "recklessly" names "Reckless"; shorter words must match exactly


def _word_in(keyword: str, tokens: set[str]) -> bool:
    return keyword in tokens or (len(keyword) >= MIN_STEM_LENGTH and any(token.startswith(keyword) for token in tokens))


def _named_in(option: UseOption, tokens: set[str]) -> bool:
    keywords = _words(option.label) - _STOP_WORDS
    return bool(keywords) and all(_word_in(keyword, tokens) for keyword in keywords)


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
        if (question := unsupported_question(view, pending, text)) is not None:
            return question
        tokens = _words(text)
        mentioned = _mentioned(view, text)

        phrase_text = _normalised(text)
        simple = _one_per_type(
            [
                option
                for option in pending.options
                if isinstance(option, SimpleOption) and _simple_matches(option, phrase_text)
            ],
            phrase_text,
        )
        targeted = self._targeted(view, pending, tokens, phrase_text, mentioned)
        other_verbs = targeted is not None or bool(tokens & _MOVE_VERBS) or bool(tokens & _ATTACK_VERBS)
        if len(simple) == 1 and not other_verbs:
            return Matched(choice=simple_choice_for(simple[0]))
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
        free_self: list[Option] = [
            option
            for option in pending.options
            if isinstance(option, UseOption)
            and option.cost == "free"
            and option.targets == [pending.actor]
            and _named_in(option, tokens)
        ]
        if free_self:  # a named free self ability ("reckless attack") wins over the attack verb and a creature mention
            return Matched(choice=_text_pairs(free_self, tokens)[0][1])
        usable: list[Option] = [
            option
            for option in pending.options
            if (isinstance(option, AttackOption | OpportunityAttackOption) and _verb_used(phrase_text, _ATTACK_VERBS))
            or (isinstance(option, UseOption) and _named_in(option, tokens))
        ]
        if not usable:
            return None
        pairs = _text_pairs(usable, tokens)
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
        answers = target_answers(usable, _names(view), MAX_ANSWERS, mentioned_ids if named else None, tokens)
        if not answers:
            return None
        return Ask(question=Question(text="Which target do you mean?", answers=answers))


def _text_triples(options: list[Option], tokens: set[str]) -> list[tuple[Option, str, Choice]]:
    """The (option, target, choice) triples of the options, with the text deciding one thing.

    When an action option and a bonus option offer the same (target, attack), only one triple stays: the action one,
    unless the text says "bonus".
    """
    attacks = [option for option in options if isinstance(option, AttackOption)]
    both = {
        (target, option.attack)
        for option in attacks
        if option.cost == "bonus_action"
        for other in attacks
        if other.cost != "bonus_action" and other.attack == option.attack
        for target in option.targets
        if target in other.targets
    }
    wants_bonus = "bonus" in tokens
    triples: list[tuple[Option, str, Choice]] = []
    for option in options:
        for target, choice in _option_pairs(option):
            if (
                isinstance(option, AttackOption)
                and isinstance(choice, AttackChoice)
                and (target, option.attack) in both
                and (option.cost == "bonus_action") != wants_bonus
            ):
                continue
            triples.append((option, target, choice))
    return triples


def _text_pairs(options: list[Option], tokens: set[str]) -> list[tuple[str, Choice]]:
    return [(target, choice) for _, target, choice in _text_triples(options, tokens)]


def _weapon_named(choice: Choice, tokens: set[str]) -> bool:
    identifier = choice.attack if isinstance(choice, AttackChoice | OpportunityAttackChoice) else ""
    return bool(identifier) and bool(set(identifier.split("_")) & tokens)
