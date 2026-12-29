import pytest

from dnd.agents.dm.creation_tools import CREATION_TOOLS
from dnd.agents.dm.skills import SKILLS, system_prompt


def test_system_prompt_joins_base_and_skill() -> None:
    text = system_prompt("creation")
    assert SKILLS["creation"].prompt in text
    assert "player_text" in text
    assert text.index("player_text") < text.index(SKILLS["creation"].prompt)


def test_unknown_skill_is_a_developer_error() -> None:
    with pytest.raises(KeyError):
        system_prompt("nope")


def test_creation_skill_lists_its_tools() -> None:
    tools = SKILLS["creation"].tools
    assert set(tools) == {"show_step", "answer_step", "go_back", "suggest_scores", "confirm_hero", "load_events"}
    assert set(tools) <= set(CREATION_TOOLS)
