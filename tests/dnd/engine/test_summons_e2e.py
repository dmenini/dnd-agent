import asyncio

import pytest

from dnd.agents import BasicPolicy
from dnd.agents.base import Controller
from dnd.content import ContentDB
from dnd.engine import apply, load_game, new_game, party_view, save_game
from dnd.engine.choices import (
    AimChoice,
    AttackOption,
    CastChoice,
    SimpleChoice,
    SummonAttackChoice,
    SummonAttackOption,
    SummonMoveOption,
)
from dnd.engine.combat import take_damage
from dnd.engine.events import AttackRolled, Event, SummonAppeared, SummonEnded
from dnd.engine.options import summon_options
from dnd.engine.state import Creature, GameState
from dnd.server.session import Step, run_session

ENCOUNTER = "summoner_trial"
CLERIC_FIRST = [20, 15, 5, 4, 3]  # maren, wren, bandit_1, bandit_2, wolf_1
WIZARD_FIRST = [15, 20, 5, 4, 3]
WEAPON = "maren.spiritual_weapon.1"
FAMILIAR = "wren.find_familiar.1"
WOLVES = ["maren.conjure_animals.1", "maren.conjure_animals.2"]
NEXT_TO_BANDIT = (11, 4)
MAREN_SPELL_ATTACK = 6  # proficiency 3 + Wisdom 3 at level 5
D20 = 12
FAILED_SAVE = 1
HEAVY_DAMAGE = 100


def _start(content: ContentDB, initiative: list[int]) -> GameState:
    state, _ = new_game(content, ENCOUNTER, 1, forced_rolls=initiative)
    return state


def _actor(state: GameState) -> str:
    assert state.pending is not None
    return state.pending.actor


def _until_turn_of(state: GameState, actor: str) -> GameState:
    """End turns until it is `actor`'s turn."""
    state, _ = apply(state, SimpleChoice(type="end_turn"))
    while _actor(state) != actor:
        state, _ = apply(state, SimpleChoice(type="end_turn"))
    return state


def _attacks_by(events: list[Event], actor: str) -> list[AttackRolled]:
    return [event for event in events if isinstance(event, AttackRolled) and event.actor == actor]


def _summon_options(state: GameState) -> list[SummonMoveOption | SummonAttackOption]:
    assert state.pending is not None
    return [option for option in state.pending.options if isinstance(option, SummonMoveOption | SummonAttackOption)]


def _break_concentration(state: GameState, caster: str) -> list[Event]:
    events: list[Event] = []
    state.dice.forced = [FAILED_SAVE]
    take_damage(state, state.creatures[caster], 1, False, events, source=state.creatures["bandit_1"])
    return events


def test_spiritual_weapon_full_fight(content: ContentDB) -> None:
    state = _start(content, CLERIC_FIRST)
    state, _ = apply(state, CastChoice(spell="spiritual_weapon", slot=2))
    state, events = apply(state, AimChoice(at=NEXT_TO_BANDIT))
    assert [event.summon for event in events if isinstance(event, SummonAppeared)] == [WEAPON]
    assert WEAPON not in state.turn_order
    assert [(option.type, option.cost) for option in _summon_options(state)] == [
        ("summon_move", "free"),
        ("summon_attack", "free"),
    ]

    state.dice.forced = [D20]
    state, events = apply(state, SummonAttackChoice(summon=WEAPON, target="bandit_1", attack="strike"))
    assert [roll.total for roll in _attacks_by(events, WEAPON)] == [D20 + MAREN_SPELL_ATTACK]

    state = _until_turn_of(state, "maren")
    costs = [(option.type, option.cost) for option in _summon_options(state)]
    assert ("summon_attack", "bonus_action") in costs
    state.dice.forced = [D20]
    state, events = apply(state, SummonAttackChoice(summon=WEAPON, target="bandit_1", attack="strike"))
    assert len(_attacks_by(events, WEAPON)) == 1

    events = _break_concentration(state, "maren")
    assert [(event.summon, event.reason) for event in events if isinstance(event, SummonEnded)] == [
        (WEAPON, "concentration")
    ]
    assert state.creatures[WEAPON].gone
    assert summon_options(state, state.creatures["maren"]) == []


def test_familiar_acts_on_own_initiative_and_never_attacks(content: ContentDB) -> None:
    state = _start(content, WIZARD_FIRST)
    state, _ = apply(state, CastChoice(spell="find_familiar", slot=1))
    assert state.turn_order[state.turn_order.index("wren") + 1] == FAMILIAR
    assert state.creatures[FAMILIAR].attacks == []

    state, _ = apply(state, SimpleChoice(type="end_turn"))
    assert _actor(state) == FAMILIAR
    assert state.pending is not None
    assert not any(isinstance(option, AttackOption) for option in state.pending.options)

    take_damage(state, state.creatures["wren"], HEAVY_DAMAGE, False, [], source=state.creatures["bandit_1"])
    assert not state.creatures["wren"].is_conscious
    assert not state.creatures[FAMILIAR].gone


def test_conjure_animals_two_wolves_act_after_owner(content: ContentDB) -> None:
    state = _start(content, CLERIC_FIRST)
    state, _ = apply(state, CastChoice(spell="conjure_animals", slot=3))
    state, events = apply(state, AimChoice(at=NEXT_TO_BANDIT))
    assert [event.summon for event in events if isinstance(event, SummonAppeared)] == WOLVES
    owner = state.turn_order.index("maren")
    assert state.turn_order[owner + 1 : owner + 3] == WOLVES

    state, _ = apply(state, SimpleChoice(type="end_turn"))
    assert _actor(state) == WOLVES[0]
    state, _ = apply(state, SimpleChoice(type="end_turn"))
    assert _actor(state) == WOLVES[1]

    events = _break_concentration(state, "maren")
    assert sorted(event.summon for event in events if isinstance(event, SummonEnded)) == WOLVES
    assert all(state.creatures[wolf].gone for wolf in WOLVES)


def test_replay_is_exact_with_summons(content: ContentDB) -> None:
    state, _ = new_game(content, ENCOUNTER, 1)
    policy = BasicPolicy()
    while state.pending is not None:
        actor = state.creatures[state.pending.actor]
        state, _ = apply(state, asyncio.run(policy.choose(party_view(state, actor.party), state.pending)))
    assert {creature_id.split(".")[1] for creature_id, creature in state.creatures.items() if creature.summon} == {
        "conjure_animals",
        "find_familiar",
    }
    assert load_game(save_game(state), content).model_dump() == state.model_dump()


@pytest.mark.asyncio
@pytest.mark.parametrize("seed", [1, 2, 3])
async def test_basic_policy_session_with_summoner_trial_finishes(content: ContentDB, seed: int) -> None:
    state, events = new_game(content, ENCOUNTER, seed)
    log: list[Event] = list(events)
    policy = BasicPolicy()

    async def emit(step: Step) -> None:
        log.extend(step.events)

    def controller_for(_state: GameState, _creature: Creature) -> Controller:
        return policy

    final = await run_session(state, dict.fromkeys(state.creatures, policy), emit, controller_for=controller_for)
    assert final.outcome is not None
    assert any(isinstance(event, SummonAppeared) for event in log)
