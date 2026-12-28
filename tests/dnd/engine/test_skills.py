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
    members = {m.ref: e.id for e in extended.encounters.values() for p in e.parties for m in p.members}
    state, _ = new_game(extended, members[character_id], seed=1)
    creature = next(c for c in state.creatures.values() if c.ref == character_id)
    assert sorted(creature.skills) == UNION
    assert creature.expertise == ["stealth"]
