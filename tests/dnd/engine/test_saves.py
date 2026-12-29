import asyncio

import pytest
from pydantic import ValidationError

from dnd.agents import BasicPolicy
from dnd.content import ContentDB
from dnd.engine import IncompatibleSave, SaveFile, apply, load_game, new_game, party_view, replay, save_game
from dnd.engine.choices import MAX_WAYPOINTS, MoveChoice, SimpleChoice
from dnd.engine.events import InitiativeRolled
from dnd.engine.heroes import Hero, HeroProfile
from dnd.engine.state import GameState

SEED = 3


def _played(content: ContentDB) -> GameState:
    state, _ = new_game(content, "wolf_ambush", seed=SEED)
    for _ in range(3):
        state, _ = apply(state, SimpleChoice(type="end_turn"))
    return state


def test_save_and_load_round_trip(content: ContentDB) -> None:
    state = _played(content)
    loaded = load_game(save_game(state), content)
    assert loaded.model_dump() == state.model_dump()
    assert len(save_game(state).choices) == 3


def test_save_survives_json(content: ContentDB) -> None:
    state = _played(content)
    restored = SaveFile.model_validate_json(save_game(state).model_dump_json())
    assert load_game(restored, content).model_dump() == state.model_dump()


@pytest.mark.parametrize("field", ["engine_version", "content_version"])
def test_incompatible_save_is_refused(content: ContentDB, field: str) -> None:
    save = save_game(new_game(content, "wolf_ambush", seed=SEED)[0]).model_copy(update={field: "other"})
    with pytest.raises(IncompatibleSave, match="other"):
        load_game(save, content)


def _played_by_policy(content: ContentDB) -> GameState:
    state, _ = new_game(content, "wolf_ambush", seed=11)
    policy = BasicPolicy()
    while state.pending is not None:
        actor = state.creatures[state.pending.actor]
        choice = asyncio.run(policy.choose(party_view(state, actor.party), state.pending))
        state, _ = apply(state, choice)
    return state


def test_via_longer_than_cap_is_rejected() -> None:
    with pytest.raises(ValidationError):
        MoveChoice(to=(1, 1), via=[(1, 1)] * (MAX_WAYPOINTS + 1))


def test_replay_yields_initial_step_then_one_per_choice(content: ContentDB) -> None:
    final = _played_by_policy(content)
    steps = list(replay(save_game(final), content))
    assert steps[0].before is steps[0].after
    assert isinstance(steps[0].events[0], InitiativeRolled)
    assert len(steps) == len(final.history) + 1
    assert steps[-1].after.model_dump() == final.model_dump()


def test_replay_refuses_other_content_version(content: ContentDB) -> None:
    state, _ = new_game(content, "wolf_ambush", seed=11)
    save = save_game(state).model_copy(update={"content_version": "other"})
    with pytest.raises(IncompatibleSave):
        next(replay(save, content))


def test_save_from_engine_0_7_is_refused(content: ContentDB) -> None:
    save = save_game(new_game(content, "wolf_ambush", seed=SEED)[0]).model_copy(update={"engine_version": "0.7.0"})
    with pytest.raises(IncompatibleSave, match=r"0\.7\.0"):
        load_game(save, content)


def test_save_with_heroes_replays_exactly(content: ContentDB) -> None:
    hurt_aria = Hero.fresh(content.characters["aria"]).model_copy(update={"damage_taken": 4})
    wren = Hero.fresh(content.characters["wren"]).model_copy(update={"spent": {"spell_slot_1": 1}})
    state, _ = new_game(content, "wolf_ambush", seed=SEED, heroes=[hurt_aria, wren], hero_party="heroes")
    for _ in range(4):
        state, _ = apply(state, SimpleChoice(type="end_turn"))
    save = save_game(state)
    assert save.heroes == [hurt_aria, wren]
    restored = SaveFile.model_validate_json(save.model_dump_json())
    assert load_game(restored, content).model_dump() == state.model_dump()


def test_save_without_heroes_still_replays(content: ContentDB) -> None:
    state = _played(content)
    save = save_game(state)
    assert (save.heroes, save.hero_party) == (None, None)
    assert load_game(save, content).model_dump() == state.model_dump()


def test_old_engine_version_is_refused(content: ContentDB) -> None:
    save = save_game(new_game(content, "wolf_ambush", seed=SEED)[0]).model_copy(update={"engine_version": "0.9.0"})
    with pytest.raises(IncompatibleSave, match=r"engine 0\.9\.0"):
        load_game(save, content)


def test_save_from_previous_engine_is_refused(content: ContentDB) -> None:
    save = save_game(new_game(content, "wolf_ambush", seed=SEED)[0]).model_copy(update={"engine_version": "0.10.0"})
    with pytest.raises(IncompatibleSave, match=r"engine 0\.10\.0"):
        load_game(save, content)


def test_save_with_profile_replays_exactly(content: ContentDB) -> None:
    profile = HeroProfile(name="Aria Vale", icon="A", backstory="A sellsword.", alignment="neutral good")
    hero = Hero.fresh(content.characters["aria"], profile)
    state, _ = new_game(content, "wolf_ambush", seed=SEED, heroes=[hero], hero_party="heroes")
    for _ in range(3):
        state, _ = apply(state, SimpleChoice(type="end_turn"))
    restored = SaveFile.model_validate_json(save_game(state).model_dump_json())
    assert restored.heroes is not None
    assert restored.heroes[0].profile == profile
    assert load_game(restored, content).model_dump() == state.model_dump()
