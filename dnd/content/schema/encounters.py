"""Maps and encounters."""

from typing import Literal, Self

from pydantic import Field, field_validator, model_validator

from dnd.content.schema.common import Cell, ContentModel


class MapDef(ContentModel):
    id: str = Field(description="Map id")
    rows: list[str] = Field(
        description="Grid rows: `#` wall, `.` floor, `,` concealed floor; all rows have the same length"
    )

    @field_validator("rows")
    @classmethod
    def _rectangular(cls, rows: list[str]) -> list[str]:
        if not rows or not rows[0]:
            msg = "map needs at least one non-empty row"
            raise ValueError(msg)
        if len({len(row) for row in rows}) != 1:
            msg = "all map rows must have the same length"
            raise ValueError(msg)
        if any(set(row) - {"#", ".", ","} for row in rows):
            msg = "map rows may only contain '#', '.' and ','"
            raise ValueError(msg)
        return rows


class MemberDef(ContentModel):
    id: str = Field(description="Instance id, unique in the encounter")
    kind: Literal["character", "monster"] = Field(description="What `ref` points to")
    ref: str = Field(description="Character or monster id")
    at: Cell = Field(description="Starting cell (x, y)")


class PartyDef(ContentModel):
    id: str = Field(description="Party id")
    name: str = Field(description="Display name")
    members: list[MemberDef] = Field(description="Party members")


class EncounterDef(ContentModel):
    id: str = Field(description="Encounter id")
    map: str = Field(description="Map id")
    parties: list[PartyDef] = Field(description="Exactly two parties")
    disengage_after_rounds: int = Field(
        default=3, ge=1, description="End as disengaged after this many full rounds without contact"
    )

    @model_validator(mode="after")
    def _two_parties(self) -> Self:
        if len(self.parties) != 2:  # noqa: PLR2004
            msg = "an encounter needs exactly 2 parties"
            raise ValueError(msg)
        return self
