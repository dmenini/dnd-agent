from collections.abc import Callable

from dnd.content import ContentDB
from dnd.engine.events import Event, InitiativeRolled
from dnd.engine.setup import new_game
from dnd.engine.state import GameState


def test_slice_characters_are_built(content: ContentDB) -> None:
    state, _ = new_game(content, "wolf_ambush", seed=1)
    aria, bram = state.creatures["aria"], state.creatures["bram"]
    assert (aria.max_hp, bram.max_hp) == (28, 28)
    assert aria.proficiency_bonus == 2
    assert {r.source for r in aria.rules} == {"defense", "improved_critical"}
    assert {a.id for a in aria.actions} == {"second_wind", "action_surge"}
    assert aria.resources == {"second_wind": 1, "action_surge": 1}
    assert "potion_of_healing" in {a.id for a in bram.actions}


def test_monsters_are_built(content: ContentDB) -> None:
    state, _ = new_game(content, "wolf_ambush", seed=1)
    wolf = state.creatures["wolf_1"]
    assert (wolf.base_ac, wolf.max_hp, wolf.level, wolf.armor, wolf.actions) == (13, 11, 0, None, [])
    assert {r.source for r in wolf.rules} == {"pack_tactics"}
    assert [a.id for a in wolf.attacks] == ["bite"]


def test_level_gates_features(content: ContentDB) -> None:
    level_one = content.characters["aria"].model_copy(update={"level": 1})
    state, _ = new_game(content.extend(characters={"aria": level_one}), "wolf_ambush", seed=1)
    assert {a.id for a in state.creatures["aria"].actions} == {"second_wind"}
    assert state.creatures["aria"].max_hp == 12


def test_initiative_order_and_event(content: ContentDB) -> None:
    state, events = new_game(content, "wolf_ambush", seed=1, forced_rolls=[10, 10, 2, 15, 9, 1])
    assert state.turn_order == ["wolf_2", "bram", "aria", "bandit_1", "wolf_1", "bandit_2"]
    assert isinstance(events[0], InitiativeRolled)
    assert state.round == 1
    assert state.pending is not None
    assert state.pending.actor == "wolf_2"


def test_same_seed_same_game(content: ContentDB) -> None:
    assert new_game(content, "wolf_ambush", seed=5) == new_game(content, "wolf_ambush", seed=5)


def test_arena_builds_custom_game(arena: Callable[..., tuple[GameState, list[Event]]]) -> None:
    state, _ = arena(
        ["....", "...."],
        [("a", "aria", "character", "aria", (0, 0)), ("b", "wolf", "monster", "wolf", (3, 1))],
    )
    assert state.parties == {"a": "a", "b": "b"}
    assert state.creatures["wolf"].position == (3, 1)
    assert state.grid.width == 4


def test_new_game_does_not_share_defs_with_content(content: ContentDB) -> None:
    state, _ = new_game(content, "wolf_ambush", seed=1)
    aria = state.creatures["aria"]
    assert aria.weapons[0] == content.weapons[aria.weapons[0].id]
    assert aria.weapons[0] is not content.weapons[aria.weapons[0].id]
    assert state.creatures["wolf_1"].attacks[0] is not content.monsters["wolf"].attacks[0]
    assert state.conditions["prone"] is not content.conditions["prone"]


def test_repeated_monster_names_are_numbered(content: ContentDB) -> None:
    state, _ = new_game(content, "wolf_ambush", seed=1)
    names = {creature_id: creature.name for creature_id, creature in state.creatures.items()}
    assert names["wolf_1"] == "Wolf 1"
    assert names["wolf_2"] == "Wolf 2"
    assert names["bandit_1"] == "Bandit 1"
    assert names["bandit_2"] == "Bandit 2"
    assert names["aria"] == "Aria"


def test_unique_monster_name_is_kept(arena: Callable[..., tuple[GameState, list[Event]]]) -> None:
    state, _ = arena(
        ["......", "......"],
        [
            ("a", "aria", "character", "aria", (0, 0)),
            ("b", "wolf_a", "monster", "wolf", (3, 1)),
            ("b", "wolf_b", "monster", "wolf", (4, 1)),
            ("b", "bandit", "monster", "bandit", (5, 1)),
        ],
    )
    assert [state.creatures[key].name for key in ("wolf_a", "wolf_b", "bandit")] == ["Wolf 1", "Wolf 2", "Bandit"]
