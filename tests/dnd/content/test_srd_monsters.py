from collections.abc import Callable

import pytest
import yaml

from dnd.content import ContentDB
from dnd.content.loader import DEFAULT_CONTENT_DIRECTORY
from dnd.engine import apply
from dnd.engine.choices import AttackChoice, AttackOption
from dnd.engine.events import Event
from dnd.engine.state import GameState

MIN_SRD_MONSTERS = 35
Arena = Callable[..., tuple[GameState, list[Event]]]
ROWS = ["########", "#......#", "#......#", "#......#", "########"]


def _srd_ids() -> list[str]:
    return [entry["id"] for entry in yaml.safe_load((DEFAULT_CONTENT_DIRECTORY / "monsters_srd.yaml").read_text())]


def test_srd_monsters_load_beside_the_hand_written_ones(content: ContentDB) -> None:
    ids = _srd_ids()
    assert len(ids) >= MIN_SRD_MONSTERS
    assert set(ids) <= content.monsters.keys()
    assert {"wolf", "ghoul"} <= content.monsters.keys()


def test_every_monster_has_tactics(content: ContentDB) -> None:
    assert [monster.id for monster in content.monsters.values() if not monster.tactics.strip()] == []


@pytest.mark.parametrize("monster_id", _srd_ids())
def test_srd_monster_attacks_a_hero_and_is_attacked(arena: Arena, monster_id: str) -> None:
    members = [("a", "hero", "character", "aria", (2, 2)), ("b", "foe", "monster", monster_id, (3, 2))]
    state, _ = arena(ROWS, members, forced_rolls=[1, 20])
    monster = state.creatures["foe"]
    options = [option for option in state.pending.options if isinstance(option, AttackOption)]  # type: ignore[union-attr]
    assert {option.attack for option in options} == {attack.id for attack in monster.attacks}
    for _ in range(monster.attacks_per_action):
        state, _ = apply(state, AttackChoice(attack=monster.attacks[0].id, target="hero"))
    assert state.creatures["foe"].budget.actions == 0
    assert state.creatures["hero"].hp <= state.creatures["hero"].max_hp
