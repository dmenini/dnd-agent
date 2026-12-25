import pytest

from dnd.content import ContentDB
from dnd.engine import IncompatibleSave, SaveFile, apply, load_game, new_game, save_game
from dnd.engine.choices import SimpleChoice
from dnd.engine.state import GameState

SEED = 3


def _played(content: ContentDB) -> GameState:
    state, _ = new_game(content, "wolf_ambush", seed=SEED)
    for _ in range(3):
        state, _ = apply(state, SimpleChoice(type="end_turn"))
    return state


def test_save_and_load_round_trip(content: ContentDB) -> None:
    state = _played(content)
    loaded = load_game(save_game(state), content)
    assert loaded.model_dump() == state.model_dump()
    assert len(save_game(state).choices) == 3


def test_save_survives_json(content: ContentDB) -> None:
    state = _played(content)
    restored = SaveFile.model_validate_json(save_game(state).model_dump_json())
    assert load_game(restored, content).model_dump() == state.model_dump()


@pytest.mark.parametrize("field", ["engine_version", "content_version"])
def test_incompatible_save_is_refused(content: ContentDB, field: str) -> None:
    save = save_game(new_game(content, "wolf_ambush", seed=SEED)[0]).model_copy(update={field: "other"})
    with pytest.raises(IncompatibleSave, match="other"):
        load_game(save, content)
