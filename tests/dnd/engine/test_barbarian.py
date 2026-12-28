from collections.abc import Callable

import pytest

from dnd.content import (
    Ability,
    ApplyConditionEffect,
    CharacterDef,
    ContentDB,
    DamageType,
    FeatureDef,
    MonsterDef,
    SaveEffect,
)
from dnd.engine import apply, new_game
from dnd.engine.choices import (
    AttackChoice,
    AttackOption,
    IllegalChoice,
    MoveChoice,
    OpportunityAttackChoice,
    SimpleChoice,
    UseChoice,
    UseOption,
)
from dnd.engine.combat import _adjust, take_damage
from dnd.engine.durations import add_condition
from dnd.engine.events import AttackRolled, ConditionAdded, ConditionRemoved, DamageDealt, Event, SavingThrowRolled
from dnd.engine.predicates import condition_ids
from dnd.engine.savingthrows import saving_throw
from dnd.engine.state import ActiveCondition, Creature, GameState
from dnd.engine.stats import armor_class

Arena = Callable[..., tuple[GameState, list[Event]]]

ROWS = ["########", "#......#", "########"]
MEMBERS = [("a", "torva", "character", "torva", (1, 1)), ("b", "wolf", "monster", "wolf", (2, 1))]
TORVA_FIRST = [20, 1]
HIT = 15
MISS = 1
GREATAXE_DIE = 6
TORVA_MAX_HP = 35
TORVA_AC = 15
RAGE_USES = 3
WOLF_HP = 50
RAW_DAMAGE = 10
SAVE_DC = 12
STRONG_ROLLS = [5, 18]
ROUNDS_OF_RAGE = 10
LOW_HP = 5


@pytest.fixture
def game(arena: Arena) -> GameState:
    state, _ = arena(ROWS, MEMBERS, forced_rolls=TORVA_FIRST)
    assert state.current_actor.id == "torva"
    state.creatures["wolf"].hp = WOLF_HP
    return state


def _rage(state: GameState, action: str = "rage") -> GameState:
    state, _ = apply(state, UseChoice(action=action, target="torva"))
    return state


def _swing(state: GameState, rolls: list[int], *, bonus: bool = False) -> tuple[GameState, list[Event]]:
    state.dice.forced.extend(rolls)
    return apply(state, AttackChoice(attack="greataxe", target="wolf", bonus=bonus))


def _end_turn(state: GameState) -> tuple[GameState, list[Event]]:
    return apply(state, SimpleChoice(type="end_turn"))


def _conditions(state: GameState) -> list[str]:
    return condition_ids(state, state.creatures["torva"])


def _raging_removals(events: list[Event]) -> list[Event]:
    return [event for event in events if isinstance(event, ConditionRemoved) and event.condition == "raging"]


def test_torva_sheet(game: GameState) -> None:
    torva = game.creatures["torva"]
    assert torva.max_hp == TORVA_MAX_HP
    assert armor_class(game, torva)[0] == TORVA_AC
    assert torva.resources["rage"] == RAGE_USES


@pytest.mark.parametrize(("raging", "amount"), [(False, 9), (True, 11)])
def test_rage_adds_two_to_strength_melee_damage(game: GameState, raging: bool, amount: int) -> None:
    if raging:
        game = _rage(game)
    _, events = _swing(game, [HIT, GREATAXE_DIE])
    (dealt,) = [event for event in events if isinstance(event, DamageDealt)]
    assert dealt.amount == amount


@pytest.mark.parametrize(
    ("damage_type", "taken"), [("slashing", 5), ("piercing", 5), ("bludgeoning", 5), ("fire", RAW_DAMAGE)]
)
def test_rage_halves_physical_damage(game: GameState, damage_type: DamageType, taken: int) -> None:
    torva, wolf = game.creatures["torva"], game.creatures["wolf"]
    assert _adjust(game, torva, wolf, damage_type, RAW_DAMAGE)[0] == RAW_DAMAGE
    game = _rage(game)
    assert _adjust(game, game.creatures["torva"], game.creatures["wolf"], damage_type, RAW_DAMAGE)[0] == taken


@pytest.mark.parametrize(("ability", "mode"), [("str", "advantage"), ("dex", "normal")])
def test_rage_gives_advantage_on_strength_saves_only(game: GameState, ability: Ability, mode: str) -> None:
    game = _rage(game)
    game.dice.forced.extend(STRONG_ROLLS)
    events: list[Event] = []
    saving_throw(game, game.creatures["torva"], ability, SAVE_DC, events, purpose="effect")
    (rolled,) = [event for event in events if isinstance(event, SavingThrowRolled)]
    assert rolled.d20.mode == mode


def test_rage_lasts_with_an_attack(game: GameState) -> None:
    game = _rage(game)
    game, _ = _swing(game, [MISS])
    game, _ = _end_turn(game)
    assert "raging" in _conditions(game)


def test_rage_lasts_with_damage_only(game: GameState) -> None:
    game = _rage(game)
    game, _ = _swing(game, [MISS])
    game, _ = _end_turn(game)
    game, _ = _end_turn(game)
    take_damage(game, game.creatures["torva"], 1, False, [], source=game.creatures["wolf"])
    game, events = _end_turn(game)
    assert "raging" in _conditions(game)
    assert _raging_removals(events) == []


def test_rage_lapses_with_neither(game: GameState) -> None:
    game = _rage(game)
    game, _ = _swing(game, [MISS])
    game, _ = _end_turn(game)
    game, _ = _end_turn(game)
    game, events = _end_turn(game)
    assert "raging" not in _conditions(game)
    assert len(_raging_removals(events)) == 1


def test_rage_lapses_on_the_rage_turn_without_an_attack(game: GameState) -> None:
    game = _rage(game)
    game, events = _end_turn(game)
    assert "raging" not in _conditions(game)
    assert len(_raging_removals(events)) == 1


def test_rage_ends_when_dropped_and_no_lapse_trigger_runs(game: GameState) -> None:
    game = _rage(game)
    torva = game.creatures["torva"]
    torva.hp = LOW_HP
    events: list[Event] = []
    take_damage(game, torva, RAW_DAMAGE, False, events, source=game.creatures["wolf"])
    assert torva.hp == 0
    assert not torva.dead
    assert "raging" not in _conditions(game)
    assert len(_raging_removals(events)) == 1
    game, later = _end_turn(game)
    assert _raging_removals(later) == []


def test_rage_ends_after_ten_rounds(game: GameState) -> None:
    game = _rage(game)
    for round_number in range(1, ROUNDS_OF_RAGE + 1):
        assert game.round == round_number
        assert "raging" in _conditions(game)
        game, _ = _swing(game, [MISS])
        game, _ = _end_turn(game)
        game, _ = _end_turn(game)
    assert game.round == ROUNDS_OF_RAGE + 1
    assert "raging" not in _conditions(game)


def test_frenzy_bonus_attack_and_exhaustion(game: GameState) -> None:
    game = _rage(game, "frenzied_rage")
    assert {"raging", "frenzied"} <= set(_conditions(game))
    game, _ = _swing(game, [MISS])
    game, _ = _end_turn(game)
    game, _ = _end_turn(game)
    assert game.pending is not None
    bonus_options = [o for o in game.pending.options if isinstance(o, AttackOption) and o.cost == "bonus_action"]
    assert len(bonus_options) == 1
    game, events = _end_turn(game)
    conditions = _conditions(game)
    assert "raging" not in conditions
    assert "frenzied" not in conditions
    assert "exhaustion" in conditions
    assert len(_raging_removals(events)) == 1
    assert [event for event in events if isinstance(event, ConditionAdded)] == [
        ConditionAdded(target="torva", condition="exhaustion")
    ]


ADVANTAGE_ROLLS = [3, HIT]
SHIELD_AC = TORVA_AC + 2
WOLF_BITE_DAMAGE_DICE = [1, 1]
DEX_SAVE_ROLLS = [3, 18]


def _modes(events: list[Event]) -> list[str]:
    return [event.d20.mode for event in events if isinstance(event, AttackRolled)]


def _attack_options(state: GameState) -> list[AttackOption]:
    assert state.pending is not None
    return [option for option in state.pending.options if isinstance(option, AttackOption)]


def _reckless_swing(state: GameState, rolls: list[int]) -> tuple[GameState, list[Event]]:
    state.dice.forced.extend(rolls)
    return apply(state, AttackChoice(attack="greataxe", target="wolf", reckless=True))


def test_torva_shield_still_adds_to_unarmored_defense(arena_content: Callable[..., ContentDB]) -> None:
    base = arena_content(ROWS, MEMBERS)
    torva: CharacterDef = base.characters["torva"].model_copy(update={"shield": "shield"})
    extended = base.extend(characters={"torva": torva})
    state, _ = new_game(extended, "arena", 1, forced_rolls=TORVA_FIRST)
    assert armor_class(state, state.creatures["torva"])[0] == SHIELD_AC


def test_rage_lasts_with_damage_taken_on_the_enemy_turn(game: GameState) -> None:
    game = _rage(game)
    game, _ = _swing(game, [MISS])
    game, _ = _end_turn(game)
    assert game.current_actor.id == "wolf"
    game.dice.forced.extend([HIT, *WOLF_BITE_DAMAGE_DICE, *STRONG_ROLLS])
    game, _ = apply(game, AttackChoice(attack="bite", target="torva"))
    assert game.creatures["torva"].hp < TORVA_MAX_HP
    game, _ = _end_turn(game)
    game, events = _end_turn(game)
    assert "raging" in _conditions(game)
    assert _raging_removals(events) == []


def test_reckless_gives_advantage_on_the_first_attack(game: GameState) -> None:
    assert [option.reckless for option in _attack_options(game)] == [True]
    _, plain = _swing(game.model_copy(deep=True), [HIT, GREATAXE_DIE])
    _, reckless = _reckless_swing(game, [*ADVANTAGE_ROLLS, GREATAXE_DIE])
    assert _modes(plain) == ["normal"]
    assert _modes(reckless) == ["advantage"]


def _surge_content(arena_content: Callable[..., ContentDB]) -> ContentDB:
    base = arena_content(ROWS, MEMBERS)
    surge = FeatureDef.model_validate(
        {
            "id": "test_surge",
            "name": "Test Surge",
            "description": "Take one additional action.",
            "actions": [
                {
                    "id": "test_surge",
                    "name": "Test Surge",
                    "description": "Take one additional action.",
                    "cost": "free",
                    "target": "self",
                    "effects": [{"type": "grant_action"}],
                }
            ],
        }
    )
    barbarian = base.classes["barbarian"]
    return base.extend(classes={"barbarian": barbarian.model_copy(update={"features": [*barbarian.features, surge]})})


def test_reckless_only_on_the_first_attack(arena_content: Callable[..., ContentDB]) -> None:
    state, _ = new_game(_surge_content(arena_content), "arena", 1, forced_rolls=TORVA_FIRST)
    state, _ = _swing(state, [MISS])
    assert state.pending is not None
    assert _attack_options(state) == []
    state, _ = apply(state, UseChoice(action="test_surge", target="torva"))
    (second,) = _attack_options(state)
    assert not second.reckless
    state.dice.forced.extend([MISS])
    with pytest.raises(IllegalChoice, match="not among the pending options"):
        apply(state, AttackChoice(attack="greataxe", target="wolf", reckless=True))


def test_attacks_against_a_reckless_barbarian_have_advantage_until_its_turn(game: GameState) -> None:
    game, _ = _reckless_swing(game, [MISS, MISS])
    game, _ = _end_turn(game)
    assert game.current_actor.id == "wolf"
    (bite,) = _attack_options(game)
    assert bite.modes == {"torva": "advantage"}
    game.dice.forced.extend([MISS, MISS])
    game, events = apply(game, AttackChoice(attack="bite", target="torva"))
    assert _modes(events) == ["advantage"]
    assert "reckless" in _conditions(game)
    game, _ = _end_turn(game)
    assert game.current_actor.id == "torva"
    assert "reckless" not in _conditions(game)


def test_reckless_gives_no_advantage_to_an_opportunity_attack(game: GameState) -> None:
    game, _ = _reckless_swing(game, [MISS, MISS])
    game, _ = _end_turn(game)
    game, _ = apply(game, MoveChoice(to=(6, 1)))
    assert game.pending is not None
    assert game.pending.actor == "torva"
    assert "reckless" in _conditions(game)
    game.dice.forced.extend([MISS])
    _, events = apply(game, OpportunityAttackChoice(attack="greataxe", target="wolf"))
    assert _modes(events) == ["normal"]


def test_frenzy_bonus_attack_is_not_reckless_but_gets_advantage(game: GameState) -> None:
    game = _rage(game, "frenzied_rage")
    game, _ = _reckless_swing(game, [MISS, MISS])
    game, _ = _end_turn(game)
    game, _ = _end_turn(game)
    game, first = _reckless_swing(game, [MISS, MISS])
    assert _modes(first) == ["advantage"]
    (bonus,) = [option for option in _attack_options(game) if option.cost == "bonus_action"]
    assert not bonus.reckless
    game, second = _swing(game, [MISS, MISS], bonus=True)
    assert _modes(second) == ["advantage"]


def test_frenzy_bonus_attack_first_may_be_reckless(game: GameState) -> None:
    game = _rage(game, "frenzied_rage")
    game, _ = _swing(game, [MISS])
    game, _ = _end_turn(game)
    game, _ = _end_turn(game)
    (bonus,) = [option for option in _attack_options(game) if option.cost == "bonus_action"]
    assert bonus.reckless
    game.dice.forced.extend([MISS, MISS])
    game, events = apply(game, AttackChoice(attack="greataxe", target="wolf", bonus=True, reckless=True))
    assert _modes(events) == ["advantage"]
    assert "reckless" in _conditions(game)
    (action,) = [option for option in _attack_options(game) if option.cost == "action"]
    assert not action.reckless


def test_danger_sense_through_an_enemy_save_effect(arena: Arena, content: ContentDB) -> None:
    wolf: MonsterDef = content.monsters["wolf"]
    dex_save = SaveEffect(
        type="save",
        ability="dex",
        dc="11",
        on_failure=[ApplyConditionEffect(type="apply_condition", condition="prone")],
    )
    bite = wolf.attacks[0].model_copy(update={"on_hit": [dex_save]})
    dex_wolf = wolf.model_copy(update={"attacks": [bite]})
    state, _ = arena(ROWS, MEMBERS, forced_rolls=[1, 20], monsters={"wolf": dex_wolf})
    assert state.current_actor.id == "wolf"
    state.dice.forced.extend([HIT, *WOLF_BITE_DAMAGE_DICE, *DEX_SAVE_ROLLS])
    _, events = apply(state, AttackChoice(attack="bite", target="torva"))
    (rolled,) = [event for event in events if isinstance(event, SavingThrowRolled)]
    assert rolled.d20.mode == "advantage"


@pytest.mark.parametrize(
    ("source", "incapacitated", "mode"),
    [("wolf", False, "advantage"), (None, False, "normal"), ("wolf", True, "normal")],
)
def test_danger_sense_needs_a_seen_source_and_a_clear_head(
    game: GameState, source: str | None, incapacitated: bool, mode: str
) -> None:
    torva = game.creatures["torva"]
    if incapacitated:
        add_condition(game, torva, ActiveCondition(condition="paralyzed", source="test"), [])
    game.dice.forced.extend(DEX_SAVE_ROLLS)
    events: list[Event] = []
    caster: Creature | None = game.creatures[source] if source else None
    saving_throw(game, torva, "dex", SAVE_DC, events, purpose="effect", source=caster)
    (rolled,) = [event for event in events if isinstance(event, SavingThrowRolled)]
    assert rolled.d20.mode == mode


def test_frenzy_exhaustion_after_full_duration(game: GameState) -> None:
    game = _rage(game, "frenzied_rage")
    for _ in range(ROUNDS_OF_RAGE):
        game, _ = _swing(game, [MISS])
        game, _ = _end_turn(game)
        game, _ = _end_turn(game)
    conditions = _conditions(game)
    assert "raging" not in conditions
    assert "exhaustion" in conditions
    assert "frenzied" not in conditions


def test_rage_is_not_offered_while_raging(game: GameState) -> None:
    def rage_actions(state: GameState) -> list[str]:
        assert state.pending is not None
        return [o.action for o in state.pending.options if isinstance(o, UseOption)]

    assert {"rage", "frenzied_rage"} <= set(rage_actions(game))
    game = _rage(game)
    assert game.pending is not None
    assert not {"rage", "frenzied_rage"} & set(rage_actions(game))
