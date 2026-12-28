import pytest

from dnd.content import ContentDB, Skill
from dnd.engine.setup import new_game

CLASS_SKILLS: list[Skill] = ["athletics", "perception"]
CHOSEN_SKILLS: list[Skill] = ["perception", "stealth"]
UNION = ["athletics", "perception", "stealth"]


@pytest.mark.parametrize("character_id", ["torva", "aria"])
def test_creature_gets_class_and_chosen_skills(content: ContentDB, character_id: str) -> None:
    definition = content.characters[character_id]
    class_def = content.classes[definition.class_id].model_copy(update={"skills": CLASS_SKILLS})
    updated = definition.model_copy(update={"skills": CHOSEN_SKILLS, "expertise": ["stealth"]})
    extended = content.extend(classes={class_def.id: class_def}, characters={character_id: updated})
    members = {
        member.ref: encounter.id
        for encounter in extended.encounters.values()
        for party in encounter.parties
        for member in party.members
    }
    state, _ = new_game(extended, members[character_id], seed=1)
    creature = next(member for member in state.creatures.values() if member.ref == character_id)
    assert sorted(creature.skills) == UNION
    assert creature.expertise == ["stealth"]


def test_monster_skills_fill_creature_skills(content: ContentDB) -> None:
    wolf = content.monsters["wolf"].model_copy(update={"skills": CHOSEN_SKILLS})
    extended = content.extend(monsters={"wolf": wolf})
    encounter = next(
        encounter.id
        for encounter in extended.encounters.values()
        if any(member.ref == "wolf" for party in encounter.parties for member in party.members)
    )
    state, _ = new_game(extended, encounter, seed=1)
    creature = next(creature for creature in state.creatures.values() if creature.ref == "wolf")
    assert creature.skills == CHOSEN_SKILLS
