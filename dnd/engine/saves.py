"""Save files: a seed plus the ordered choices replay to the same state."""

from pydantic import BaseModel, ConfigDict

from dnd.content import ContentDB
from dnd.engine.apply import apply
from dnd.engine.choices import Choice
from dnd.engine.setup import new_game
from dnd.engine.state import GameState

ENGINE_VERSION = "0.2.0"


class IncompatibleSave(ValueError):  # noqa: N818
    """Raised when a save was made by another engine or content version."""


class SaveFile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    engine_version: str
    content_version: str
    encounter: str
    seed: int
    choices: list[Choice]


def save_game(state: GameState) -> SaveFile:
    return SaveFile(
        engine_version=ENGINE_VERSION,
        content_version=state.content_version,
        encounter=state.encounter,
        seed=state.seed,
        choices=list(state.history),
    )


def load_game(save: SaveFile, content: ContentDB) -> GameState:
    if save.engine_version != ENGINE_VERSION or save.content_version != content.version:
        msg = (
            f"save is for engine {save.engine_version}/content {save.content_version}, "
            f"running engine {ENGINE_VERSION}/content {content.version}"
        )
        raise IncompatibleSave(msg)
    state, _ = new_game(content, save.encounter, save.seed)
    for choice in save.choices:
        state, _ = apply(state, choice)
    return state
