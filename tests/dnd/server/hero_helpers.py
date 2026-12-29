"""Heroes for the server tests."""

from dnd.content import default_content
from dnd.engine.creation import Answer, CreationDraft, answer, current_step, finish
from dnd.engine.heroes import Hero, HeroProfile
from tests.dnd.engine.creation_helpers import first_legal_answer

CONTENT = default_content()


def make_hero(name: str, taken_ids: tuple[str, ...] = ()) -> Hero:
    draft = answer(CONTENT, CreationDraft(), Answer(kind="class", picks=("fighter",)))
    while current_step(CONTENT, draft).kind != "profile":
        draft = answer(CONTENT, draft, first_legal_answer(CONTENT, draft))
    draft = answer(CONTENT, draft, Answer(kind="profile", profile=HeroProfile(name=name)))
    draft = answer(CONTENT, draft, Answer(kind="review"))
    return finish(CONTENT, draft, taken_ids=taken_ids)
