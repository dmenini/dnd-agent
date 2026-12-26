from pydantic import BaseModel, Field


class ToolsConfig(BaseModel):
    pass


class LLMConfig(BaseModel):
    # No temperature: Sonnet 5.5 and newer models reject a non-default value, so the model default applies.
    name: str
    region: str = "eu-central-1"


class LLMsConfig(BaseModel):
    npc: LLMConfig
    character_creation: LLMConfig
    map: LLMConfig


class PromptsConfig(BaseModel):
    npc: str
    map: str
    dm: str
    character_builder: str


class AgentConfig(BaseModel):
    mock_character: bool = False
    retries: int = 3
    llm: LLMsConfig
    prompts: PromptsConfig
    decision_node: dict = Field(default_factory=dict)


class Config(BaseModel):
    agent: AgentConfig
    generate_map: bool = False
    map_size: tuple[int, int] = (12, 8)
    max_players: int = 2
