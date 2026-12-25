import pytest

from dnd.content import ContentDB
from dnd.engine.profiles import attack_profiles
from dnd.engine.setup import new_game
from dnd.engine.state import ActiveCondition
from dnd.engine.stats import armor_class, crit_threshold, speed_ft


@pytest.mark.parametrize(("member", "expected"), [("aria", 19), ("bram", 14), ("wolf_1", 13), ("bandit_1", 12)])
def test_armor_class_of_slice_creatures(content: ContentDB, member: str, expected: int) -> None:
    state, _ = new_game(content, "wolf_ambush", seed=1)
    total, contributions = armor_class(state, state.creatures[member])
    assert total == expected
    assert sum(item.value or 0 for item in contributions if item.kind == "add") == expected


def test_aria_armor_class_breakdown(content: ContentDB) -> None:
    state, _ = new_game(content, "wolf_ambush", seed=1)
    _, contributions = armor_class(state, state.creatures["aria"])
    assert [(item.source, item.value) for item in contributions] == [
        ("chain_mail", 16),
        ("dex_mod", 0),
        ("shield", 2),
        ("defense", 1),
    ]


def test_shield_bonus_comes_from_content(content: ContentDB) -> None:
    state, _ = new_game(content, "wolf_ambush", seed=1)
    aria = state.creatures["aria"]
    assert aria.shield is not None
    aria.shield = aria.shield.model_copy(update={"base_ac": 3})
    total, contributions = armor_class(state, aria)
    assert total == 20
    assert ("shield", 3) in [(item.source, item.value) for item in contributions]


def test_attack_profiles_of_bram(content: ContentDB) -> None:
    state, _ = new_game(content, "wolf_ambush", seed=1)
    longbow, shortsword = attack_profiles(state.creatures["bram"])
    assert (longbow.to_hit, longbow.damage, longbow.normal_range_ft) == (5, "1d8 + 3", 150)
    assert (shortsword.to_hit, shortsword.damage) == (5, "1d6 + 3")


def test_aria_uses_one_handed_longsword_with_shield(content: ContentDB) -> None:
    state, _ = new_game(content, "wolf_ambush", seed=1)
    (longsword,) = attack_profiles(state.creatures["aria"])
    assert (longsword.to_hit, longsword.damage, longsword.reach_ft) == (5, "1d8 + 3", 5)


def test_versatile_weapon_two_handed_without_shield(content: ContentDB) -> None:
    state, _ = new_game(content, "wolf_ambush", seed=1)
    aria = state.creatures["aria"].model_copy(update={"shield": None})
    (longsword,) = attack_profiles(aria)
    assert longsword.damage == "1d10 + 3"


def test_monster_profile_uses_stat_block(content: ContentDB) -> None:
    state, _ = new_game(content, "wolf_ambush", seed=1)
    (bite,) = attack_profiles(state.creatures["wolf_1"])
    assert (bite.to_hit, bite.damage, [part.source for part in bite.to_hit_parts]) == (4, "2d4+2", ["stat_block"])


def test_crit_threshold_champion_is_19(content: ContentDB) -> None:
    state, _ = new_game(content, "wolf_ambush", seed=1)
    assert crit_threshold(state, state.creatures["aria"]) == 19
    assert crit_threshold(state, state.creatures["wolf_1"]) == 20


def test_unconscious_speed_is_zero(content: ContentDB) -> None:
    state, _ = new_game(content, "wolf_ambush", seed=1)
    aria = state.creatures["aria"]
    assert speed_ft(state, aria) == 30
    aria.conditions.append(ActiveCondition(condition="unconscious", source="test", expires="never"))
    assert speed_ft(state, aria) == 0
