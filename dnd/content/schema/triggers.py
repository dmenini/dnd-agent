"""Triggers: when a hook fires for the owner, apply effects."""

from typing import Literal, Self

from pydantic import Field, model_validator

from dnd.content.schema.common import ContentModel
from dnd.content.schema.effects import Effect
from dnd.content.schema.predicates import Predicate

Hook = Literal["turn_start", "turn_end", "made_attack", "took_damage", "dealt_damage", "condition_ended"]

_HOOKS_WITHOUT_OTHER: tuple[Hook, ...] = ("turn_start", "turn_end", "condition_ended")


class TriggerDef(ContentModel):
    on: Hook = Field(description="The hook that fires this trigger")
    when: Predicate | None = Field(
        default=None, description="Predicate evaluated with the owner as actor and the other creature as target"
    )
    condition: str | None = Field(default=None, description="For condition_ended only: the condition id that ended")
    target: Literal["self", "other"] = Field(
        default="self", description="Who the effects hit: the owner, or the creature on the far side of the hook"
    )
    effects: list[Effect] = Field(description="Effects applied when the trigger fires")
    ask: bool = Field(default=False, description="Reserved: ask the owner before firing. Not supported yet")

    @model_validator(mode="after")
    def _check_fields_for_hook(self) -> Self:
        if self.ask:
            msg = "ask: true is not supported yet"
            raise ValueError(msg)
        if self.condition is not None and self.on != "condition_ended":
            msg = f"condition is allowed only for condition_ended, not {self.on}"
            raise ValueError(msg)
        if self.target == "other" and self.on in _HOOKS_WITHOUT_OTHER:
            msg = f"target: other is not allowed for {self.on}, which has no other creature"
            raise ValueError(msg)
        return self
