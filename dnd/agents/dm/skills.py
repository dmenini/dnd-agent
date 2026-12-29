"""Skills: an instruction pack and a tool set per phase. The server picks the skill, the agent does not."""

from dataclasses import dataclass
from pathlib import Path

_PROMPTS = Path(__file__).parent / "prompts"


@dataclass(frozen=True)
class SkillDef:
    name: str
    prompt: str
    tools: tuple[str, ...]


SKILLS: dict[str, SkillDef] = {
    "creation": SkillDef(
        name="creation",
        prompt=(_PROMPTS / "creation.md").read_text(encoding="utf-8"),
        tools=("show_step", "answer_step", "go_back", "suggest_scores", "confirm_hero", "load_events"),
    ),
}


def system_prompt(skill_name: str) -> str:
    """The base prompt and the skill prompt. An unknown skill is a developer error (`KeyError`)."""
    skill = SKILLS[skill_name]
    return (_PROMPTS / "base.md").read_text(encoding="utf-8") + "\n\n" + skill.prompt
