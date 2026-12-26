from collections.abc import Callable, Mapping, Sequence

import pytest

from dnd.content import Cell, ContentDB, EncounterDef, MapDef, MemberDef, MonsterDef, PartyDef, default_content
from dnd.engine.events import Event
from dnd.engine.setup import new_game
from dnd.engine.state import GameState


@pytest.fixture
def content() -> ContentDB:
    return default_content()


Member = tuple[str, str, str, str, Cell]


@pytest.fixture
def arena_content(content: ContentDB) -> Callable[..., ContentDB]:
    """Content with a custom map and an encounter `arena` on it. Members are (party_id, member_id, kind, ref, at)."""

    def build(
        rows: list[str],
        members: list[Member],
        monsters: Mapping[str, MonsterDef] | None = None,
        disengage_after_rounds: int = 3,
    ) -> ContentDB:
        party_ids = list(dict.fromkeys(party_id for party_id, *_ in members))
        parties = [
            PartyDef(
                id=party_id,
                name=party_id,
                members=[
                    MemberDef(id=member_id, kind=kind, ref=ref, at=at)  # type: ignore[arg-type]
                    for member_party, member_id, kind, ref, at in members
                    if member_party == party_id
                ],
            )
            for party_id in party_ids
        ]
        return content.extend(
            monsters=monsters or {},
            maps={"arena": MapDef(id="arena", rows=rows)},
            encounters={
                "arena": EncounterDef(
                    id="arena", map="arena", parties=parties, disengage_after_rounds=disengage_after_rounds
                )
            },
        )

    return build


@pytest.fixture
def arena(arena_content: Callable[..., ContentDB]) -> Callable[..., tuple[GameState, list[Event]]]:
    """Build a game on a custom map. Members are (party_id, member_id, kind, ref, at); `monsters` adds content."""

    def build(
        rows: list[str],
        members: list[Member],
        seed: int = 1,
        forced_rolls: Sequence[int] = (),
        monsters: Mapping[str, MonsterDef] | None = None,
        disengage_after_rounds: int = 3,
    ) -> tuple[GameState, list[Event]]:
        extended = arena_content(rows, members, monsters, disengage_after_rounds)
        return new_game(extended, "arena", seed, forced_rolls=forced_rolls)

    return build
