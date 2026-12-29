from typing import Any

import pytest

from dnd.content import ContentDB
from dnd.engine import new_game
from dnd.engine.heroes import Hero
from dnd.engine.setup import build_hero

ENCOUNTER = "wolf_ambush"
SEED = 1
HERO_PARTY = "heroes"
ARIA_CELL = (2, 4)
BRAM_CELL = (1, 6)
DAMAGE = 5


def _heroes(content: ContentDB, *ids: str) -> list[Hero]:
    return [Hero.fresh(content.characters[hero_id]) for hero_id in ids]


def test_new_game_without_heroes_unchanged(content: ContentDB) -> None:
    plain, _ = new_game(content, ENCOUNTER, SEED)
    fresh_heroes, _ = new_game(content, ENCOUNTER, SEED, heroes=_heroes(content, "aria", "bram"), hero_party=HERO_PARTY)
    assert plain.creatures["aria"].hp == plain.creatures["aria"].max_hp
    assert fresh_heroes.creatures == plain.creatures
    assert fresh_heroes.turn_order == plain.turn_order


def test_new_game_with_heroes_replaces_party(content: ContentDB) -> None:
    state, _ = new_game(content, ENCOUNTER, SEED, heroes=_heroes(content, "wren", "bram"), hero_party=HERO_PARTY)
    assert "aria" not in state.creatures
    assert state.creatures["wren"].position == ARIA_CELL
    assert state.creatures["bram"].position == BRAM_CELL
    assert state.creatures["wren"].party == HERO_PARTY


def test_build_hero_applies_damage_spent_items_exhaustion(content: ContentDB) -> None:
    fresh = Hero.fresh(content.characters["wren"])
    hero = fresh.model_copy(
        update={
            "damage_taken": DAMAGE,
            "spent": {"spell_slot_1": 1},
            "items": {"potion_of_healing": 1},
            "exhaustion": 2,
        }
    )
    creature = build_hero(content, hero, HERO_PARTY, ARIA_CELL)
    full = build_hero(content, fresh, HERO_PARTY, ARIA_CELL)
    assert creature.hp == creature.max_hp - DAMAGE
    assert creature.resources["spell_slot_1"] == full.resources["spell_slot_1"] - 1
    assert creature.max_resources == full.max_resources
    assert creature.items == {"potion_of_healing": 1}
    assert any(action.id == "potion_of_healing" for action in creature.actions)
    assert [active.condition for active in creature.conditions] == ["exhaustion", "exhaustion"]


def test_spent_above_max_is_clamped_and_unknown_id_ignored(content: ContentDB) -> None:
    hero = Hero.fresh(content.characters["wren"]).model_copy(
        update={"spent": {"spell_slot_1": 99, "no_such_resource": 3}, "damage_taken": 1}
    )
    creature = build_hero(content, hero, HERO_PARTY, ARIA_CELL)
    assert creature.resources["spell_slot_1"] == 0
    assert "no_such_resource" not in creature.resources


def _kwargs(content: ContentDB, *ids: str, **update: Any) -> dict[str, Any]:
    heroes = [
        hero.model_copy(update=update) if index == 0 else hero for index, hero in enumerate(_heroes(content, *ids))
    ]
    return {"heroes": heroes, "hero_party": HERO_PARTY}


@pytest.mark.parametrize(
    ("ids", "extra", "update", "message"),
    [
        (("aria", "bram", "wren"), {}, {}, "more heroes than start cells"),
        (("aria",), {}, {"definition": "clash"}, "hero id clashes with a member id"),
        (("aria",), {}, {"damage_taken": 999}, "hero is at 0 HP"),
        (("aria",), {"hero_party": "nobody"}, {}, "unknown hero_party"),
        (("aria",), {"hero_party": None}, {}, "hero_party is required with heroes"),
        (("aria",), {}, {"definition": "weapon"}, "unknown weapon 'no_such_weapon'"),
    ],
)
def test_new_game_rejects(
    content: ContentDB, ids: tuple[str, ...], extra: dict[str, Any], update: dict[str, Any], message: str
) -> None:
    definition = content.characters["aria"]
    if update.get("definition") == "clash":
        update = {"definition": definition.model_copy(update={"id": "wolf_1"})}
    elif update.get("definition") == "weapon":
        update = {"definition": definition.model_copy(update={"weapons": ["no_such_weapon"]})}
    kwargs = {**_kwargs(content, *ids, **update), **extra}
    with pytest.raises(ValueError, match=message):
        new_game(content, ENCOUNTER, SEED, **kwargs)


def _aria(content: ContentDB, **changes: Any) -> Hero:
    return Hero.fresh(content.characters["aria"]).model_copy(update=changes)


def test_new_game_rejects_hero_party_without_heroes(content: ContentDB) -> None:
    with pytest.raises(ValueError, match="hero_party needs heroes"):
        new_game(content, ENCOUNTER, SEED, hero_party=HERO_PARTY)


def test_new_game_rejects_no_heroes(content: ContentDB) -> None:
    with pytest.raises(ValueError, match="no heroes"):
        new_game(content, ENCOUNTER, SEED, heroes=[], hero_party=HERO_PARTY)


def test_new_game_rejects_duplicate_hero_ids(content: ContentDB) -> None:
    with pytest.raises(ValueError, match="duplicate hero id 'aria'"):
        new_game(content, ENCOUNTER, SEED, heroes=[_aria(content), _aria(content)], hero_party=HERO_PARTY)


@pytest.mark.parametrize(
    ("items", "message"),
    [({"no_such_item": 1}, "unknown consumable 'no_such_item'")],
)
def test_new_game_rejects_bad_items(content: ContentDB, items: dict[str, int], message: str) -> None:
    hero = Hero.model_construct(**{**_aria(content).__dict__, "items": items})
    with pytest.raises(ValueError, match=message):
        new_game(content, ENCOUNTER, SEED, heroes=[hero], hero_party=HERO_PARTY)


@pytest.mark.parametrize(
    "changes",
    [{"spells": ["no_such_spell"]}, {"class_id": "no_such_class"}, {"items": {"no_such_item": 1}}],
)
def test_new_game_rejects_unknown_content_in_definition(content: ContentDB, changes: dict[str, Any]) -> None:
    definition = content.characters["aria"].model_copy(update=changes)
    with pytest.raises(ValueError, match="invalid hero"):
        new_game(content, ENCOUNTER, SEED, heroes=[Hero.fresh(definition)], hero_party=HERO_PARTY)


@pytest.mark.parametrize("field", ["spent", "items"])
def test_hero_rejects_negative_counts(content: ContentDB, field: str) -> None:
    with pytest.raises(ValueError, match="greater than or equal to 0"):
        Hero.model_validate({**_aria(content).model_dump(), field: {"x": -1}})
