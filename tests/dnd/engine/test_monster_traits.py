from collections.abc import Callable

import pytest

from dnd.content import ContentDB, FeatureDef
from dnd.engine import apply
from dnd.engine.choices import SimpleOption, UseChoice, UseOption
from dnd.engine.events import Event
from dnd.engine.state import GameState

Arena = Callable[..., tuple[GameState, list[Event]]]

ROWS = ["########", "#......#", "#......#", "#......#", "########"]
MEMBERS = [("a", "hero", "character", "aria", (2, 2)), ("b", "foe", "monster", "foe", (5, 2))]
FOE_FIRST = [1, 20]
WOLF_WIS_MOD = 1  # wis 12; a monster has no spellcasting ability, so the spell DC is 0
NIMBLE = FeatureDef(id="nimble", name="Nimble", description="Disengage or Hide.", bonus_actions=["disengage", "hide"])
POUNCE = FeatureDef.model_validate(
    {
        "id": "pounce",
        "name": "Pounce",
        "description": "A free burst of speed, once.",
        "resources": [{"id": "pounce", "max": "1", "recharge": "short_rest"}],
        "actions": [
            {
                "id": "pounce",
                "name": "Pounce",
                "description": "Dodge for free.",
                "cost": "free",
                "uses": "pounce",
                "target": "self",
                "effects": [{"type": "apply_condition", "condition": "dodging"}],
            }
        ],
    }
)


def _foe_game(arena: Arena, content: ContentDB, *traits: FeatureDef) -> GameState:
    foe = content.monsters["wolf"].model_copy(update={"id": "foe", "traits": list(traits)})
    state, _ = arena(ROWS, MEMBERS, forced_rolls=FOE_FIRST, monsters={"foe": foe})
    assert state.current_actor.id == "foe"
    return state


def _bonus_types(state: GameState) -> set[str]:
    return {
        option.type
        for option in state.pending.options  # type: ignore[union-attr]
        if isinstance(option, SimpleOption) and option.cost == "bonus_action"
    }


@pytest.mark.parametrize(
    ("traits", "granted", "offered"),
    [([NIMBLE], ["disengage", "hide"], {"disengage"}), ([], [], set())],  # Hide needs a place to hide; the map is open
)
def test_trait_bonus_actions_become_bonus_options(
    arena: Arena, content: ContentDB, traits: list[FeatureDef], granted: list[str], offered: set[str]
) -> None:
    state = _foe_game(arena, content, *traits)
    assert state.creatures["foe"].bonus_simple_actions == granted
    assert _bonus_types(state) == offered


def test_trait_action_with_a_resource_is_usable_once(arena: Arena, content: ContentDB) -> None:
    state = _foe_game(arena, content, POUNCE)
    assert state.creatures["foe"].resources == {"pounce": 1}

    def offered(current: GameState) -> bool:
        return any(isinstance(option, UseOption) and option.action == "pounce" for option in current.pending.options)  # type: ignore[union-attr]

    assert offered(state)
    state, _ = apply(state, UseChoice(action="pounce", target="foe"))
    assert state.creatures["foe"].resources == {"pounce": 0}
    assert not offered(state)


@pytest.mark.parametrize("monster_id", ["wolf", "ghoul", "briar_troll"])
def test_existing_monsters_build_without_trait_extras(arena: Arena, monster_id: str) -> None:
    members = [("a", "hero", "character", "aria", (2, 2)), ("b", "foe", "monster", monster_id, (5, 2))]
    state, _ = arena(ROWS, members, forced_rolls=FOE_FIRST)
    foe = state.creatures["foe"]
    assert (foe.actions, foe.resources, foe.bonus_simple_actions) == ([], {}, [])


def test_trait_resources_see_the_same_variables_as_class_features(arena: Arena, content: ContentDB) -> None:
    uses = FeatureDef.model_validate(
        {
            "id": "rally",
            "name": "Rally",
            "description": "Uses equal to the spell DC.",
            "resources": [{"id": "rally", "max": "spell_dc + wis_mod", "recharge": "long_rest"}],
        }
    )
    assert _foe_game(arena, content, uses).creatures["foe"].resources == {"rally": WOLF_WIS_MOD}
