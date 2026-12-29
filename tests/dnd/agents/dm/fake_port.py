"""A creation port over a real draft, for the DM tool tests."""

from dnd.agents.dm.creation_tools import render_step
from dnd.agents.dm.events import EventLog
from dnd.content import Ability, ContentDB
from dnd.engine.creation import Answer, CreationDraft, IllegalAnswer, Step, answer, back, current_step, finish
from dnd.engine.creation import recommended_answers as engine_recommended
from dnd.engine.heroes import Hero
from tests.dnd.engine.creation_helpers import first_legal_answer


class FakePort:
    def __init__(self, content: ContentDB, draft: CreationDraft | None = None) -> None:
        self.content = content
        self.draft = draft or CreationDraft()
        self.events = EventLog()
        self.confirmed = 0

    def view_text(self) -> str:
        return render_step(current_step(self.content, self.draft))

    def choose(self, creation_answer: Answer) -> None:
        self.draft = answer(self.content, self.draft, creation_answer)

    def back(self) -> None:
        self.draft = back(self.draft)

    def step(self) -> Step:
        return current_step(self.content, self.draft)

    def recommended_scores(self) -> dict[Ability, int] | None:
        if self.step().kind != "abilities" or self.draft.class_id is None:
            return None
        return engine_recommended(self.content, self.draft.class_id)

    def confirm(self) -> tuple[str, Hero]:
        if self.step().kind != "review":
            raise IllegalAnswer("creation is not complete")
        self.confirmed += 1
        finished = answer(self.content, self.draft, Answer(kind="review"))
        return "fake_campaign", finish(self.content, finished)


def port_at(content: ContentDB, kind: str, class_id: str = "rogue") -> FakePort:
    """A port whose draft is walked with first legal answers until the step is `kind`."""
    port = FakePort(content)
    if kind == "class":
        return port
    port.choose(Answer(kind="class", picks=(class_id,)))
    while port.step().kind != kind:
        port.choose(first_legal_answer(content, port.draft))
    return port
