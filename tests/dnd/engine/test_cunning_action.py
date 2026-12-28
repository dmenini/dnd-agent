from collections.abc import Callable

import pytest

from dnd.content import ContentDB, FeatureDef
from dnd.engine import apply, new_game
from dnd.engine.choices import AttackChoice, IllegalChoice, SimpleChoice, SimpleOption
from dnd.engine.events import AttackRolled
from dnd.engine.state import GameState

CONCEALED_ROWS = ["#######", "#,....#", "#######"]
MEMBERS = [("a", "bram", "character", "bram", (1, 1)), ("b", "wolf", "monster", "wolf", (5, 1))]
BRAM_FIRST = [20, 1]
STEALTH_ROLL = 15
FOUND_ROLL = 15
MISS_ROLL = 1
CUNNING = FeatureDef(
    id="cunning_action",
    name="Cunning Action",
    description="Dash, Disengage or Hide as a bonus action",
    bonus_actions=["dash", "disengage", "hide"],
)


@pytest.fixture
def cunning_game(arena_content: Callable[..., ContentDB]) -> Callable[[bool], GameState]:
    def build(with_feature: bool) -> GameState:
        content = arena_content(CONCEALED_ROWS, MEMBERS)
        if with_feature:
            fighter = content.classes["fighter"]
            content = content.extend(
                classes={"fighter": fighter.model_copy(update={"features": [*fighter.features, CUNNING]})}
            )
        bram = content.characters["bram"].model_copy(update={"skills": ["stealth"]})
        state, _ = new_game(content.extend(characters={"bram": bram}), "arena", 1, forced_rolls=BRAM_FIRST)
        assert state.current_actor.id == "bram"
        return state

    return build


def _offered(state: GameState) -> set[tuple[str, str]]:
    assert state.pending is not None
    return {(option.type, option.cost) for option in state.pending.options if isinstance(option, SimpleOption)}


BONUS_OPTIONS = {("dash", "bonus_action"), ("disengage", "bonus_action"), ("hide", "bonus_action")}


@pytest.mark.parametrize("with_feature", [True, False], ids=["rogue", "fighter"])
def test_cunning_action_offers_bonus_options(cunning_game: Callable[[bool], GameState], with_feature: bool) -> None:
    offered = _offered(cunning_game(with_feature))
    assert ("dash", "action") in offered
    assert offered >= BONUS_OPTIONS if with_feature else not BONUS_OPTIONS & offered


def test_bonus_dash_spends_bonus_action_only(cunning_game: Callable[[bool], GameState]) -> None:
    state = cunning_game(True)
    before = state.creatures["bram"].budget
    after, _ = apply(state, SimpleChoice(type="dash", bonus=True))
    budget = after.creatures["bram"].budget
    assert (budget.actions, budget.bonus_actions) == (before.actions, 0)
    assert budget.movement_left_ft > before.movement_left_ft


def test_bonus_choice_after_bonus_spent_is_illegal(cunning_game: Callable[[bool], GameState]) -> None:
    state, _ = apply(cunning_game(True), SimpleChoice(type="dash", bonus=True))
    with pytest.raises(IllegalChoice):
        apply(state, SimpleChoice(type="disengage", bonus=True))


def test_bonus_choice_without_feature_is_illegal(cunning_game: Callable[[bool], GameState]) -> None:
    with pytest.raises(IllegalChoice):
        apply(cunning_game(False), SimpleChoice(type="dash", bonus=True))


def test_bonus_flag_on_an_action_only_type_is_illegal(cunning_game: Callable[[bool], GameState]) -> None:
    with pytest.raises(IllegalChoice):
        apply(cunning_game(True), SimpleChoice(type="dodge", bonus=True))


def test_bonus_hide_then_attack_with_advantage(cunning_game: Callable[[bool], GameState]) -> None:
    state = cunning_game(True)
    state.dice.forced.append(STEALTH_ROLL)
    hidden, _ = apply(state, SimpleChoice(type="hide", bonus=True))
    assert hidden.creatures["bram"].budget.actions == state.creatures["bram"].budget.actions
    hidden.dice.forced.extend([FOUND_ROLL, MISS_ROLL])
    _, events = apply(hidden, AttackChoice(attack="longbow", target="wolf"))
    roll = next(event for event in events if isinstance(event, AttackRolled))
    assert roll.d20.mode == "advantage"


def test_end_turn_still_matches(cunning_game: Callable[[bool], GameState]) -> None:
    after, _ = apply(cunning_game(True), SimpleChoice(type="end_turn"))
    assert after.current_actor.id != "bram"
