from collections.abc import Callable, Mapping, Sequence
from typing import Literal

import pytest

from dnd.content import (
    Cell,
    ConditionDef,
    ContentDB,
    EncounterDef,
    MapDef,
    MemberDef,
    MonsterDef,
    PartyDef,
    SpellDef,
    SummonEffect,
    default_content,
)
from dnd.engine.events import Event
from dnd.engine.setup import new_game
from dnd.engine.state import Creature, GameState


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


DEFAULT_ROWS = ["############", "#..........#", "#..........#", "#..........#", "############"]
DEFAULT_INITIATIVE = [20, 1, 1, 1]


@pytest.fixture
def make_spell() -> Callable[..., SpellDef]:
    """Build a SpellDef from a minimal valid base (a cantrip that targets one enemy). `fields` override the base."""

    def build(spell_id: str = "test_spell", **fields: object) -> SpellDef:
        base: dict[str, object] = {
            "id": spell_id,
            "name": spell_id,
            "description": "A test spell.",
            "level": 0,
            "school": "evocation",
            "cost": "action",
            "range_ft": 60,
            "target": {"type": "creature"},
        }
        return SpellDef.model_validate({**base, **fields})

    return build


@pytest.fixture
def wren_game(arena_content: Callable[..., ContentDB]) -> Callable[..., GameState]:
    """A game on `arena` where Wren knows `spells` and acts first. Members are (party_id, member_id, kind, ref, at)."""

    def build(
        spells: Sequence[SpellDef],
        members: list[Member],
        rows: list[str] | None = None,
        forced_rolls: Sequence[int] = (),
        conditions: Mapping[str, ConditionDef] | None = None,
    ) -> GameState:
        content = arena_content(rows or DEFAULT_ROWS, members)
        wren = content.characters["wren"].model_copy(update={"spells": [spell.id for spell in spells]})
        extended = content.extend(
            spells={spell.id: spell for spell in spells}, characters={"wren": wren}, conditions=conditions or {}
        )
        initiative = DEFAULT_INITIATIVE[: len(members)]
        state, _ = new_game(extended, "arena", 1, forced_rolls=[*initiative, *forced_rolls])
        return state

    return build


ROWS = ["#######", "#.....#", "#.....#", "#.....#", "#######"]
MEMBERS = [("heroes", "wren", "character", "wren", (1, 1)), ("foes", "wolf", "monster", "wolf", (5, 3))]
SPELL_ID = "call_pack"
WREN_SPELL_ATTACK = 5
WREN_WIS_MOD = 1

Control = Literal["own_turn", "commanded"]
Summoner = Callable[..., tuple[GameState, Creature, SpellDef, SummonEffect]]


@pytest.fixture
def summoner(make_spell: Callable[..., SpellDef], wren_game: Callable[..., GameState]) -> Summoner:
    """A game where Wren knows a summon spell. Returns the state, Wren, the spell and its summon effect."""

    def build(
        control: Control = "own_turn",
        count: int = 1,
        target: str = "self",
        concentration: bool = True,
        **summon_fields: object,
    ) -> tuple[GameState, Creature, SpellDef, SummonEffect]:
        summon = {
            "type": "summon",
            "monster": "wolf",
            "control": control,
            "count": count,
            "until": {"type": "rounds", "rounds": 10},
            **summon_fields,
        }
        spell = make_spell(
            SPELL_ID, level=1, concentration=concentration, range_ft=30, target={"type": target}, effects=[summon]
        )
        state = wren_game([spell], MEMBERS, rows=ROWS)
        effect = spell.effects[0]
        assert isinstance(effect, SummonEffect)
        return state, state.creatures["wren"], spell, effect

    return build
