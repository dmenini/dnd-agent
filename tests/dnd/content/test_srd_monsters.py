from collections.abc import Callable

import pytest
import yaml

from dnd.content import ContentDB, default_content
from dnd.content.loader import DEFAULT_CONTENT_DIRECTORY
from dnd.engine import apply
from dnd.engine.choices import AttackChoice, SimpleChoice, SimpleOption
from dnd.engine.events import AttackRolled, Event
from dnd.engine.state import GameState

MIN_SRD_MONSTERS = 41
NIMBLE_ESCAPE_MONSTERS = ["goblin_minion", "panther", "tiger"]
PACK_TACTICS_MONSTERS = ["baboon", "hyena", "vulture", "giant_rat", "warrior_infantry", "tough"]
Arena = Callable[..., tuple[GameState, list[Event]]]
NATURAL_TWENTY = 20
SURVIVES_A_CRIT_HP = 500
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


def _attack_cases() -> list[tuple[str, str]]:
    content = default_content()
    return [(monster_id, attack.id) for monster_id in _srd_ids() for attack in content.monsters[monster_id].attacks]


@pytest.mark.parametrize(("monster_id", "attack_id"), _attack_cases())
def test_every_srd_attack_resolves_against_a_hero_and_a_hero_hits_back(
    arena: Arena, monster_id: str, attack_id: str
) -> None:
    members = [("a", "hero", "character", "aria", (2, 2)), ("b", "foe", "monster", monster_id, (3, 2))]
    state, _ = arena(ROWS, members, forced_rolls=[20, 1, NATURAL_TWENTY])
    state.creatures["foe"].max_hp = state.creatures["foe"].hp = SURVIVES_A_CRIT_HP
    state, events = apply(state, AttackChoice(attack="longsword", target="foe"))
    assert any(isinstance(event, AttackRolled) and event.target == "foe" for event in events)
    foe = state.creatures["foe"]
    assert foe.hp < foe.max_hp or "slashing" in foe.immunities
    state, _ = apply(state, SimpleChoice(type="end_turn"))
    state, events = apply(state, AttackChoice(attack=attack_id, target="hero"))
    assert any(isinstance(event, AttackRolled) and event.actor == "foe" for event in events)


@pytest.mark.parametrize("monster_id", NIMBLE_ESCAPE_MONSTERS)
def test_nimble_escape_monsters_can_disengage_as_a_bonus_action(arena: Arena, monster_id: str) -> None:
    members = [("a", "hero", "character", "aria", (2, 2)), ("b", "foe", "monster", monster_id, (6, 2))]
    state, _ = arena(ROWS, members, forced_rolls=[1, 20])
    assert "disengage" in state.creatures["foe"].bonus_simple_actions
    assert any(
        isinstance(option, SimpleOption) and (option.type, option.cost) == ("disengage", "bonus_action")
        for option in state.pending.options  # type: ignore[union-attr]
    )


@pytest.mark.parametrize("monster_id", PACK_TACTICS_MONSTERS)
def test_pack_tactics_monsters_carry_the_rule(arena: Arena, monster_id: str) -> None:
    members = [("a", "hero", "character", "aria", (2, 2)), ("b", "foe", "monster", monster_id, (6, 2))]
    state, _ = arena(ROWS, members, forced_rolls=[1, 20])
    assert [rule.source for rule in state.creatures["foe"].rules] == ["pack_tactics"]
