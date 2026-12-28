import pytest
from pydantic import ValidationError

from dnd.content import ContentDB
from dnd.engine.abilities import variables_for
from dnd.engine.profiles import attack_profiles
from dnd.engine.setup import new_game
from dnd.engine.stats import armor_class

WREN_SPELLS = [
    "fire_bolt",
    "ray_of_frost",
    "shocking_grasp",
    "magic_missile",
    "burning_hands",
    "thunderwave",
    "scorching_ray",
    "shatter",
    "misty_step",
    "find_familiar",
]
WOLF_AMBUSH_MEMBERS = [
    ("heroes", "aria", "character", "aria", (2, 4)),
    ("heroes", "bram", "character", "bram", (1, 6)),
    ("raiders", "wolf_1", "monster", "wolf", (12, 2)),
    ("raiders", "wolf_2", "monster", "wolf", (13, 7)),
    ("raiders", "bandit_1", "monster", "bandit", (14, 4)),
    ("raiders", "bandit_2", "monster", "bandit", (13, 5)),
]


def test_wren_is_a_level_3_caster(content: ContentDB) -> None:
    state, _ = new_game(content, "wolf_pack", 1)
    wren = state.creatures["wren"]
    assert wren.max_hp == 20
    assert wren.resources["spell_slot_1"] == 4
    assert wren.resources["spell_slot_2"] == 2
    assert "spell_slot_3" not in wren.resources
    assert [spell.id for spell in wren.spells] == WREN_SPELLS
    variables = variables_for(wren, spell_level=2)
    assert (variables["spell_attack"], variables["spell_dc"], variables["spell_level"]) == (5, 13, 2)
    assert armor_class(state, wren)[0] == 12


def test_non_casters_have_no_spell_numbers(content: ContentDB) -> None:
    state, _ = new_game(content, "wolf_pack", 1)
    aria = state.creatures["aria"]
    variables = variables_for(aria)
    assert (variables["spell_attack"], variables["spell_dc"]) == (0, 0)
    assert aria.spells == []
    assert not any(name.startswith("spell_slot") for name in aria.resources)


def test_quarterstaff_is_proficient_by_id(content: ContentDB) -> None:
    state, _ = new_game(content, "wolf_pack", 1)
    (quarterstaff,) = attack_profiles(state.creatures["wren"])
    assert quarterstaff.to_hit == -1 + 2


def test_wolf_ambush_unchanged(content: ContentDB) -> None:
    encounter = content.encounters["wolf_ambush"]
    members = [
        (party.id, member.id, member.kind, member.ref, member.at)
        for party in encounter.parties
        for member in party.members
    ]
    assert members == WOLF_AMBUSH_MEMBERS


@pytest.mark.parametrize(
    ("group", "expected"),
    [(["wolf_1", "wolf_2", "bandit_1"], 2), (["wolf_3", "wolf_4", "bandit_2"], 2)],
)
def test_wolf_pack_groups_fit_one_sphere(content: ContentDB, group: list[str], expected: int) -> None:
    state, _ = new_game(content, "wolf_pack", 1)
    cells = [state.creatures[creature_id].position for creature_id in group]
    assert max(x for x, _ in cells) - min(x for x, _ in cells) <= expected
    assert max(y for _, y in cells) - min(y for _, y in cells) <= expected


def test_state_copies_share_defs_within_a_game(content: ContentDB) -> None:
    state, _ = new_game(content, "wolf_pack", 1)
    copied = state.model_copy(deep=True)
    assert copied.creatures["wren"] is not state.creatures["wren"]
    assert copied.creatures["wren"].spells[0] is state.creatures["wren"].spells[0]
    with pytest.raises(ValidationError):
        copied.creatures["wren"].spells[0].range_ft = 5  # type: ignore[misc]
