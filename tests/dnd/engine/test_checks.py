from collections.abc import Callable

import pytest

from dnd.content import Ability, Rule, Skill
from dnd.engine import party_events
from dnd.engine.abilities import ability_mod
from dnd.engine.checks import passive_score, roll_check
from dnd.engine.events import AbilityCheckRolled, Event
from dnd.engine.state import GameState, SourcedRule

ROWS = ["########", "#......#", "########"]
MEMBERS = [("a", "torva", "character", "torva", (1, 1)), ("b", "wolf", "monster", "wolf", (2, 1))]
TORVA_FIRST = [20, 1]
D20 = 11
SKILL_BONUS = 2
PASSIVE_BASE = 10
PASSIVE_ADVANTAGE = 5
FLAT_ADD = 5

Arena = Callable[..., tuple[GameState, list[Event]]]


@pytest.fixture
def game(arena: Arena) -> GameState:
    state, _ = arena(ROWS, MEMBERS, forced_rolls=TORVA_FIRST)
    assert state.current_actor.id == "torva"
    return state


def _check(state: GameState, ability: Ability, skill: Skill | None = None) -> AbilityCheckRolled:
    events: list[Event] = []
    roll_check(state, "torva", ability=ability, skill=skill, events=events)
    (rolled,) = [event for event in events if isinstance(event, AbilityCheckRolled)]
    return rolled


@pytest.mark.parametrize(
    ("skills", "expertise", "multiplier"),
    [([], [], 0), (["stealth"], [], 1), (["stealth"], ["stealth"], 2)],
    ids=["plain", "proficient", "expert"],
)
def test_check_adds_proficiency_and_expertise(
    game: GameState, skills: list[Skill], expertise: list[Skill], multiplier: int
) -> None:
    torva = game.creatures["torva"]
    torva.skills, torva.expertise = skills, expertise
    game.dice.forced.append(D20)
    rolled = _check(game, "dex", "stealth")
    expected = D20 + ability_mod(torva.abilities["dex"]) + multiplier * torva.proficiency_bonus
    assert rolled.total == expected


@pytest.mark.parametrize(("skill", "ability", "bonus"), [("stealth", "dex", SKILL_BONUS), ("athletics", "str", 0)])
def test_rule_with_skill_only_matches_that_skill(game: GameState, skill: Skill, ability: Ability, bonus: int) -> None:
    torva = game.creatures["torva"]
    torva.rules.append(SourcedRule(source="test", rule=Rule(affects="ability_check", skill="stealth", add=SKILL_BONUS)))
    game.dice.forced.append(D20)
    rolled = _check(game, ability, skill)
    assert rolled.total == D20 + ability_mod(torva.abilities[ability]) + bonus


@pytest.mark.parametrize(("ability", "mode"), [("str", "advantage"), ("dex", "normal")])
def test_rule_ability_filter_applies_to_checks(game: GameState, ability: Ability, mode: str) -> None:
    game.creatures["torva"].rules.append(
        SourcedRule(source="test", rule=Rule(affects="ability_check", ability="str", advantage=True))
    )
    game.dice.forced.extend([D20, D20])
    assert _check(game, ability).d20.mode == mode


@pytest.mark.parametrize(("advantage", "extra"), [(False, 0), (True, PASSIVE_ADVANTAGE)])
def test_passive_score(game: GameState, advantage: bool, extra: int) -> None:
    torva = game.creatures["torva"]
    torva.skills = ["perception"]
    if advantage:
        torva.rules.append(
            SourcedRule(source="test", rule=Rule(affects="ability_check", skill="perception", advantage=True))
        )
    expected = PASSIVE_BASE + ability_mod(torva.abilities["wis"]) + torva.proficiency_bonus + extra
    assert passive_score(game, "torva", "perception") == expected


def test_passive_score_skips_dice_rules(game: GameState) -> None:
    torva = game.creatures["torva"]
    torva.rules.append(SourcedRule(source="test", rule=Rule(affects="ability_check", add="1d4")))
    before = list(game.dice.forced)
    assert passive_score(game, "torva", "perception") == PASSIVE_BASE + ability_mod(torva.abilities["wis"])
    assert game.dice.forced == before


def test_check_event_hidden_from_other_party(game: GameState) -> None:
    game.dice.forced.append(D20)
    rolled = _check(game, "dex", "stealth")
    assert rolled in party_events(game, game, "a", [rolled])
    assert party_events(game, game, "b", [rolled]) == []


def test_passive_score_keeps_flat_adds(game: GameState) -> None:
    torva = game.creatures["torva"]
    torva.rules.append(SourcedRule(source="test", rule=Rule(affects="ability_check", skill="perception", add="5")))
    assert passive_score(game, "torva", "perception") == PASSIVE_BASE + ability_mod(torva.abilities["wis"]) + FLAT_ADD
