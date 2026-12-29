from dnd.content import ContentDB, Skill
from dnd.engine.setup import new_game

CLASS_SKILLS: list[Skill] = ["athletics", "perception"]
CHOSEN_SKILLS: list[Skill] = ["perception", "stealth"]
UNION = ["athletics", "perception", "stealth"]


def test_creature_gets_class_and_chosen_skills(content: ContentDB) -> None:
    character_id = "aria"
    definition = content.characters[character_id]
    class_def = content.classes[definition.class_id].model_copy(update={"skills": CLASS_SKILLS, "creation": None})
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
