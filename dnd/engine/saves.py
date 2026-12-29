"""Save files: a seed plus the ordered choices replay to the same state."""

from collections.abc import Iterator
from typing import NamedTuple

from pydantic import BaseModel, ConfigDict

from dnd.content import ContentDB
from dnd.engine.apply import apply
from dnd.engine.choices import Choice
from dnd.engine.events import Event
from dnd.engine.heroes import Hero
from dnd.engine.setup import new_game
from dnd.engine.state import GameState

ENGINE_VERSION = "0.10.0"


class IncompatibleSave(ValueError):  # noqa: N818
    """Raised when a save was made by another engine or content version."""


class SaveFile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    engine_version: str
    content_version: str
    encounter: str
    seed: int
    choices: list[Choice]
    heroes: list[Hero] | None = None
    hero_party: str | None = None


def save_game(state: GameState) -> SaveFile:
    return SaveFile(
        engine_version=ENGINE_VERSION,
        content_version=state.content_version,
        encounter=state.encounter,
        seed=state.seed,
        choices=list(state.history),
        heroes=state.heroes,
        hero_party=state.hero_party,
    )


class ReplayStep(NamedTuple):
    before: GameState
    after: GameState
    events: list[Event]


def replay(save: SaveFile, content: ContentDB) -> Iterator[ReplayStep]:
    if save.engine_version != ENGINE_VERSION or save.content_version != content.version:
        msg = (
            f"save is for engine {save.engine_version}/content {save.content_version}, "
            f"running engine {ENGINE_VERSION}/content {content.version}"
        )
        raise IncompatibleSave(msg)
    state, events = new_game(content, save.encounter, save.seed, heroes=save.heroes, hero_party=save.hero_party)
    yield ReplayStep(state, state, events)
    for choice in save.choices:
        before = state
        state, events = apply(before, choice)
        yield ReplayStep(before, state, events)


def load_game(save: SaveFile, content: ContentDB) -> GameState:
    for step in replay(save, content):
        state = step.after
    return state
