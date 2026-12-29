"""Shared helpers for the creation tests."""

import random

from dnd.content import STANDARD_ARRAY, Ability, ContentDB
from dnd.engine.creation import Answer, CreationDraft, current_step
from dnd.engine.heroes import HeroProfile

ABILITY_ORDER: tuple[Ability, ...] = ("str", "dex", "con", "int", "wis", "cha")
FIXED_PROFILE = HeroProfile(name="Aria Vale", icon="A", backstory="A sellsword.")


def first_legal_answer(content: ContentDB, draft: CreationDraft, rng: random.Random | None = None) -> Answer:
    """A legal answer for the current step: the first options, or random ones when `rng` is given."""
    step = current_step(content, draft)
    ids = [option.id for option in step.options]
    if step.kind == "abilities":
        assert draft.class_id is not None
        creation = content.classes[draft.class_id].creation
        assert creation is not None
        abilities = dict(creation.recommended_abilities)
        if rng is not None:
            values = list(STANDARD_ARRAY)
            rng.shuffle(values)
            abilities = dict(zip(ABILITY_ORDER, values, strict=True))
        return Answer(kind="abilities", abilities=abilities)
    if step.kind == "profile":
        return Answer(kind="profile", profile=FIXED_PROFILE)
    if step.kind == "review":
        return Answer(kind="review")
    picks = tuple(rng.sample(ids, step.count) if rng is not None else ids[: step.count])
    return Answer(kind=step.kind, picks=picks, feature_id=step.feature_id)
