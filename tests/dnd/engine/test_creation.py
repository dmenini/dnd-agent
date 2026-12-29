import pytest

from dnd.content import ContentDB
from dnd.engine.creation import Answer, CreationDraft, IllegalAnswer, answer, back, current_step
from dnd.engine.heroes import HeroProfile
from tests.dnd.engine.creation_helpers import first_legal_answer

STEP_KINDS_AT_LEVEL_ONE = {
    "fighter": ["class", "abilities", "skills", "equipment", "feature", "profile", "review"],
    "rogue": ["class", "abilities", "skills", "expertise", "equipment", "profile", "review"],
    "barbarian": ["class", "abilities", "skills", "equipment", "profile", "review"],
    "wizard": ["class", "abilities", "skills", "equipment", "cantrips", "spells", "profile", "review"],
    "cleric": ["class", "abilities", "skills", "equipment", "cantrips", "spells", "subclass", "profile", "review"],
}


def _draft_for(content: ContentDB, class_id: str, level: int = 1) -> CreationDraft:
    return answer(content, CreationDraft(level=level), Answer(kind="class", picks=(class_id,)))


def _walk(content: ContentDB, draft: CreationDraft, stop_before: str | None = None) -> tuple[CreationDraft, list[str]]:
    kinds = [] if draft.class_id is None else ["class"]
    while True:
        try:
            step = current_step(content, draft)
        except IllegalAnswer:
            return draft, kinds
        if step.kind == stop_before:
            return draft, kinds
        kinds.append(step.kind)
        draft = answer(content, draft, first_legal_answer(content, draft))


@pytest.mark.parametrize("class_id", list(STEP_KINDS_AT_LEVEL_ONE))
def test_step_order_per_class(content: ContentDB, class_id: str) -> None:
    _, kinds = _walk(content, _draft_for(content, class_id))
    assert kinds == STEP_KINDS_AT_LEVEL_ONE[class_id]


def test_first_step_is_class_with_every_class_offered(content: ContentDB) -> None:
    step = current_step(content, CreationDraft())
    assert step.kind == "class"
    assert {option.id for option in step.options} == set(content.classes)


def test_wizard_level_two_has_subclass_step(content: ContentDB) -> None:
    _, kinds = _walk(content, _draft_for(content, "wizard", level=2))
    assert kinds.index("subclass") == kinds.index("profile") - 1


def test_class_skill_is_not_offered_as_a_pick(content: ContentDB) -> None:
    step = current_step(content, _draft_for(content, "rogue"))
    assert step.kind == "abilities"
    draft, _ = _walk(content, _draft_for(content, "rogue"), stop_before="skills")
    options = {option.id for option in current_step(content, draft).options}
    assert not options & {"stealth", "perception"}


def test_expertise_options_are_the_proficient_skills(content: ContentDB) -> None:
    draft, _ = _walk(content, _draft_for(content, "rogue"), stop_before="expertise")
    options = {option.id for option in current_step(content, draft).options}
    assert options == {"stealth", "perception", *draft.skills}


def _at_step(content: ContentDB, class_id: str, kind: str) -> CreationDraft:
    draft, _ = _walk(content, _draft_for(content, class_id), stop_before=kind)
    return draft


@pytest.mark.parametrize(
    ("class_id", "kind", "make_answer"),
    [
        ("wizard", "abilities", lambda: Answer(kind="skills", picks=("arcana", "history"))),
        ("wizard", "skills", lambda: Answer(kind="skills", picks=("athletics", "history"))),
        ("wizard", "skills", lambda: Answer(kind="skills", picks=("arcana",))),
        ("wizard", "skills", lambda: Answer(kind="skills", picks=("arcana", "arcana"))),
        ("rogue", "skills", lambda: Answer(kind="skills", picks=("stealth", "athletics", "deception", "insight"))),
        (
            "wizard",
            "abilities",
            lambda: Answer(
                kind="abilities", abilities={"str": 15, "dex": 15, "con": 13, "int": 12, "wis": 10, "cha": 8}
            ),
        ),
        ("wizard", "abilities", lambda: Answer(kind="abilities", abilities={"str": 15, "dex": 14})),
        ("wizard", "profile", lambda: Answer(kind="profile", profile=HeroProfile(name="   "))),
        ("wizard", "equipment", lambda: Answer(kind="equipment", picks=("no_such_package",))),
        ("wizard", "equipment", lambda: Answer(kind="equipment", picks=())),
    ],
)
def test_illegal_answers_leave_draft_unchanged(
    content: ContentDB, class_id: str, kind: str, make_answer: object
) -> None:
    draft = _at_step(content, class_id, kind)
    before = draft.model_copy(deep=True)
    with pytest.raises(IllegalAnswer):
        answer(content, draft, make_answer())  # type: ignore[operator]
    assert draft == before


def test_back_clears_later_answers(content: ContentDB) -> None:
    draft = _at_step(content, "wizard", "equipment")
    assert draft.skills
    previous = back(draft)
    assert previous.skills == ()
    assert previous.trail == draft.trail[:-1]
    assert previous.abilities == draft.abilities


def test_back_clears_choice_of_a_feature_step(content: ContentDB) -> None:
    draft = _at_step(content, "fighter", "profile")
    assert draft.feature_choices
    assert back(draft).feature_choices == {}


def test_back_on_empty_draft_is_noop() -> None:
    draft = CreationDraft()
    assert back(draft) == draft


def test_changing_class_resets_later_answers(content: ContentDB) -> None:
    draft = _at_step(content, "wizard", "equipment")
    changed = answer(content, draft, Answer(kind="class", picks=("fighter",)))
    assert changed == _draft_for(content, "fighter")


def test_same_class_keeps_answers(content: ContentDB) -> None:
    draft = _at_step(content, "wizard", "equipment")
    assert answer(content, draft, Answer(kind="class", picks=("wizard",))) == draft


def test_complete_draft_has_no_next_step(content: ContentDB) -> None:
    draft, _ = _walk(content, _draft_for(content, "fighter"))
    with pytest.raises(IllegalAnswer, match="creation is complete"):
        current_step(content, draft)
    with pytest.raises(IllegalAnswer):
        answer(content, draft, Answer(kind="review"))
