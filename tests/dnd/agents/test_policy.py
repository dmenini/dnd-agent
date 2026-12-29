from collections.abc import Callable

import pytest

from dnd.agents import BasicPolicy
from dnd.content import ContentDB
from dnd.engine import apply, party_view
from dnd.engine.choices import (
    AimChoice,
    AimOption,
    AttackChoice,
    AttackOption,
    CastChoice,
    Choice,
    MoveChoice,
    OpportunityAttackChoice,
    PendingChoice,
    SimpleChoice,
    SimpleOption,
    SummonAttackChoice,
    SummonMoveChoice,
    UseChoice,
)
from dnd.engine.events import AttackRolled, Event
from dnd.engine.geometry import distance_ft
from dnd.engine.state import Concentration, GameState, Sighting
from dnd.engine.view import PartyView
from dnd.server.session import Step, run_session
from tests.dnd.conftest import SPELL_ID, Summoner

Arena = Callable[..., tuple[GameState, list[Event]]]

ROWS = ["############", "#..........#", "#..........#", "#..........#", "############"]
HERO_FIRST = [20, 1]


def _duel(hero_at: tuple[int, int], wolf_at: tuple[int, int]) -> list[tuple[str, str, str, str, tuple[int, int]]]:
    return [("a", "hero", "character", "aria", hero_at), ("b", "wolf", "monster", "wolf", wolf_at)]


async def _decide(state: GameState) -> Choice:
    assert state.pending is not None
    actor = state.creatures[state.pending.actor]
    return await BasicPolicy().choose(party_view(state, actor.party), state.pending)


@pytest.mark.asyncio
async def test_policy_attacks_nearest(arena: Arena) -> None:
    members = [*_duel((3, 2), (4, 2)), ("b", "wolf2", "monster", "wolf", (6, 2))]
    state, _ = arena(ROWS, members, forced_rolls=HERO_FIRST)
    choice = await _decide(state)
    assert isinstance(choice, AttackChoice)
    assert choice.target == "wolf"


@pytest.mark.asyncio
async def test_policy_moves_toward_enemy(arena: Arena) -> None:
    state, _ = arena(ROWS, _duel((1, 2), (9, 2)), forced_rolls=HERO_FIRST)
    choice = await _decide(state)
    assert isinstance(choice, MoveChoice)
    assert choice.to == (7, 1)  # ties on distance and feet go to the lowest y


@pytest.mark.asyncio
async def test_policy_ends_turn_when_nothing_to_do(arena: Arena) -> None:
    # Wolf is walled off, so no attack is possible and no move gets closer.
    rows = ["#########", "#...#...#", "#...#...#", "#########"]
    state, _ = arena(rows, _duel((1, 1), (7, 1)), forced_rolls=HERO_FIRST)
    state, _ = apply(state, SimpleChoice(type="end_turn"))
    state, _ = apply(state, SimpleChoice(type="end_turn"))
    choice = await _decide(state)
    assert choice == SimpleChoice(type="end_turn")


@pytest.mark.asyncio
async def test_policy_takes_opportunity_attack(arena: Arena) -> None:
    state, _ = arena(ROWS, _duel((3, 2), (4, 2)), forced_rolls=HERO_FIRST)
    state, _ = apply(state, MoveChoice(to=(1, 2)))
    assert state.pending is not None
    assert state.pending.kind == "reaction"
    choice = await _decide(state)
    assert choice == OpportunityAttackChoice(attack="bite", target="hero")


# Column x=8 is a full wall: the right side (x 9-10) is out of sight from the left.
WALLED_ROWS = ["############", "#.......#..#", "#.......#..#", "#.......#..#", "############"]


@pytest.mark.parametrize(
    ("sightings", "expected"),
    [
        ([Sighting(creature="wolf", cell=(6, 1), round=1)], (6, 1)),
        (
            [Sighting(creature="wolf", cell=(6, 1), round=1), Sighting(creature="wolf2", cell=(6, 3), round=2)],
            (6, 3),
        ),
    ],
    ids=["one sighting", "newest sighting wins"],
)
@pytest.mark.asyncio
async def test_policy_moves_toward_last_sighting(
    arena: Arena, sightings: list[Sighting], expected: tuple[int, int]
) -> None:
    members = [*_duel((1, 2), (9, 1)), ("b", "wolf2", "monster", "wolf", (10, 3))]
    state, _ = arena(WALLED_ROWS, members, forced_rolls=[20, 1, 1])
    state.sightings["a"] = sightings
    assert [(seen.creature, seen.cell, seen.round) for seen in party_view(state, "a").last_seen] == [
        (seen.creature, seen.cell, seen.round) for seen in sightings
    ]
    assert await _decide(state) == MoveChoice(to=expected)


class _HideThenWait:
    """Walks behind the wall on its first turn, then only ends turns and declines reactions."""

    def __init__(self, hide_at: tuple[int, int]) -> None:
        self._hide_at: tuple[int, int] | None = hide_at

    async def choose(self, view: PartyView, pending: PendingChoice) -> Choice:
        if pending.kind == "reaction":
            return SimpleChoice(type="decline")
        if self._hide_at is not None:
            hide_at, self._hide_at = self._hide_at, None
            return MoveChoice(to=hide_at)
        return SimpleChoice(type="end_turn")


@pytest.mark.asyncio
async def test_policy_hunts_until_it_finds_the_enemy(arena: Arena) -> None:
    # The wall at x=7 (rows 2-3) hides (8, 3) from the hero at (1, 3).
    rows = ["##########", "#........#", "#......#.#", "#......#.#", "##########"]
    state, _ = arena(rows, _duel((1, 3), (4, 1)), forced_rolls=[1, 20])
    assert state.pending is not None
    assert state.pending.actor == "wolf"
    seen: list[Event] = []

    async def collect(step: Step) -> None:
        seen.extend(step.events)

    final = await run_session(state, {"hero": BasicPolicy(), "wolf": _HideThenWait((8, 3))}, collect)
    assert any(isinstance(event, AttackRolled) and event.actor == "hero" for event in seen)
    assert final.outcome is not None
    assert (final.outcome.result, final.outcome.winner) == ("victory", "a")


SPELL_ROWS = [
    "##############",
    "#.......#....#",
    "#.......#....#",
    "#.......#....#",
    "#.......#....#",
    "#.......#....#",
    "##############",
]
WREN = ("a", "wren", "character", "wren", (2, 3))


def _wolf(wolf_id: str, at: tuple[int, int]) -> tuple[str, str, str, str, tuple[int, int]]:
    return ("b", wolf_id, "monster", "wolf", at)


async def _wren_choice(policy: BasicPolicy, state: GameState) -> Choice:
    assert state.pending is not None
    return await policy.choose(party_view(state, "a"), state.pending)


@pytest.mark.asyncio
async def test_policy_casts_area_on_group(arena: Arena) -> None:
    state, _ = arena(SPELL_ROWS, [WREN, _wolf("wolf_1", (6, 3)), _wolf("wolf_2", (7, 3))], forced_rolls=[20, 1, 1])
    policy = BasicPolicy()
    cast = await _wren_choice(policy, state)
    assert cast == CastChoice(spell="shatter", slot=2)  # the wolves are out of Burning Hands reach
    state, _ = apply(state, CastChoice(spell="shatter", slot=2))
    aim = await _wren_choice(policy, state)
    assert isinstance(aim, AimChoice)
    assert aim.sculpt == []


def _between_wolves(arena: Arena) -> GameState:
    # Aria stands between the wolves, so every aim that hits both wolves also hits her.
    members = [WREN, ("a", "aria", "character", "aria", (6, 3)), _wolf("wolf_1", (6, 2)), _wolf("wolf_2", (6, 4))]
    state, _ = arena(SPELL_ROWS, members, forced_rolls=[20, 1, 1, 1])
    state, _ = apply(state, CastChoice(spell="shatter", slot=2))
    return state


@pytest.mark.asyncio
async def test_policy_sculpts_the_allies_it_hits(arena: Arena) -> None:
    choice = await _wren_choice(BasicPolicy(), _between_wolves(arena))
    assert isinstance(choice, AimChoice)
    assert "aria" in choice.sculpt


@pytest.mark.asyncio
async def test_policy_skips_area_when_ally_hit(arena: Arena) -> None:
    state = _between_wolves(arena)
    assert state.pending is not None
    options = [
        option.model_copy(update={"sculpt_max": 0}) if isinstance(option, AimOption) else option
        for option in state.pending.options
    ]
    state = state.model_copy(update={"pending": state.pending.model_copy(update={"options": options})})
    policy = BasicPolicy()
    choice = await _wren_choice(policy, state)
    assert choice == SimpleChoice(type="cancel")
    turn, _ = apply(state, choice)
    again = await _wren_choice(policy, turn)
    assert again != CastChoice(spell="shatter", slot=2)  # a cancelled spell is not retried this turn


@pytest.mark.asyncio
async def test_policy_uses_fire_bolt_at_range(content: ContentDB, wren_game: Callable[..., GameState]) -> None:
    spells = [content.spells[spell] for spell in content.characters["wren"].spells if spell != "find_familiar"]
    state = wren_game(spells, [WREN, _wolf("wolf_1", (6, 3))], rows=SPELL_ROWS)  # no summon to call first
    choice = await _wren_choice(BasicPolicy(), state)
    assert choice == CastChoice(spell="fire_bolt", targets=["wolf_1"])


CLERIC_ROWS = ["############", "#..........#", "#..........#", "#..........#", "############"]
IONE = ("a", "ione", "character", "ione", (2, 2))
ARIA = ("a", "aria", "character", "aria", (3, 2))
GHOUL = ("b", "ghoul", "monster", "ghoul", (6, 2))
IONE_FIRST = [20, 1, 1]


@pytest.mark.asyncio
async def test_basic_policy_heals_a_bloodied_ally(arena: Arena) -> None:
    state, _ = arena(CLERIC_ROWS, [IONE, ARIA, GHOUL], forced_rolls=IONE_FIRST)
    state.creatures["aria"].hp = 3
    assert state.pending is not None
    choice = await BasicPolicy().choose(party_view(state, "a"), state.pending)
    assert choice == CastChoice(spell="healing_word", slot=1, targets=["aria"])


@pytest.mark.asyncio
async def test_basic_policy_blesses_once(arena: Arena) -> None:
    state, _ = arena(CLERIC_ROWS, [IONE, ARIA, GHOUL], forced_rolls=IONE_FIRST)
    policy = BasicPolicy()
    assert state.pending is not None
    first = await policy.choose(party_view(state, "a"), state.pending)
    assert first == CastChoice(spell="bless", slot=1, targets=["aria", "ione"])
    state, _ = arena(CLERIC_ROWS, [IONE, ARIA, GHOUL], forced_rolls=IONE_FIRST)
    state.creatures["ione"].concentration = Concentration(spell="bless", ends_round=11)  # as on her next turn
    assert state.pending is not None
    second = await policy.choose(party_view(state, "a"), state.pending)
    assert second == CastChoice(spell="sacred_flame", targets=["ghoul"])


TORVA = ("a", "torva", "character", "torva", (1, 2))
RAGE_ROWS = ["############", "#..........#", "#..........#", "#..........#", "############"]


TorvaGame = Callable[..., GameState]


@pytest.fixture
def torva_game(arena: Arena) -> TorvaGame:
    """Torva at (1, 2), acting first, against wolves at the given cells: `wolf`, then `wolf_2`, ..."""

    def build(*wolf_cells: tuple[int, int]) -> GameState:
        names = ["wolf", *(f"wolf_{index}" for index in range(2, len(wolf_cells) + 1))]
        wolves = [("b", name, "monster", "wolf", cell) for name, cell in zip(names, wolf_cells, strict=True)]
        state, _ = arena(RAGE_ROWS, [TORVA, *wolves], forced_rolls=[*HERO_FIRST, *([1] * (len(wolves) - 1))])
        assert state.current_actor.id == "torva"
        return state

    return build


def _two_foes(arena: Arena) -> GameState:
    members = [
        ("a", "hero", "character", "aria", (3, 2)),
        ("b", "bram", "character", "aria", (4, 2)),
        ("b", "cora", "character", "aria", (4, 3)),
    ]
    state, _ = arena(ROWS, members, forced_rolls=[20, 1, 1])
    return state


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("wolf_at", "expected"),
    [((4, 2), UseChoice(action="rage", target="torva")), ((10, 2), MoveChoice(to=(7, 1)))],
    ids=["foe within movement and reach", "foe out of reach"],
)
async def test_policy_rages_when_a_foe_is_near(
    torva_game: TorvaGame, wolf_at: tuple[int, int], expected: Choice
) -> None:
    assert await _decide(torva_game(wolf_at)) == expected


@pytest.mark.asyncio
async def test_policy_does_not_rage_for_a_downed_foe(torva_game: TorvaGame) -> None:
    state = torva_game((2, 2), (10, 2))
    state.creatures["wolf"].hp = 0
    choice = await _decide(state)
    assert choice == UseChoice(action="reckless_attack", target="torva")  # no rage first


@pytest.mark.asyncio
async def test_policy_does_not_frenzy(torva_game: TorvaGame) -> None:
    choice = await _decide(torva_game((2, 2)))  # both rages are offered; exhaustion makes frenzy a bad default
    assert choice == UseChoice(action="rage", target="torva")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("hp_share", "expected"),
    [
        (1.0, UseChoice(action="reckless_attack", target="torva")),
        (0.4, AttackChoice(attack="greataxe", target="wolf")),
    ],
    ids=["full hp", "40 percent"],
)
async def test_policy_goes_reckless_above_half_hp(torva_game: TorvaGame, hp_share: float, expected: Choice) -> None:
    state = torva_game((2, 2))
    state.creatures["torva"].hp = int(state.creatures["torva"].max_hp * hp_share)
    state, _ = apply(state, UseChoice(action="rage", target="torva"))
    assert await _decide(state) == expected


@pytest.mark.asyncio
async def test_policy_takes_a_bonus_attack(torva_game: TorvaGame) -> None:
    state = torva_game((2, 2))
    state.creatures["wolf"].hp = 50  # survives every swing
    state, _ = apply(state, UseChoice(action="frenzied_rage", target="torva"))
    state.dice.forced.extend([1])  # a miss keeps the rage alive: it ends when you neither attack nor take damage
    state, _ = apply(state, AttackChoice(attack="greataxe", target="wolf"))
    state, _ = apply(state, SimpleChoice(type="end_turn"))
    state, _ = apply(state, SimpleChoice(type="end_turn"))  # the wolf's turn
    reckless = await _decide(state)  # a turn with both an action attack and a frenzy bonus attack on offer
    assert reckless == UseChoice(action="reckless_attack", target="torva")
    state, _ = apply(state, reckless)
    action_attack = await _decide(state)
    assert action_attack == AttackChoice(attack="greataxe", target="wolf")
    state, _ = apply(state, action_attack)
    assert await _decide(state) == AttackChoice(attack="greataxe", target="wolf", bonus=True)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("downed", "target"),
    [(["bram"], "cora"), (["bram", "cora"], "bram")],
    ids=["a_standing_target_first", "nearest_when_all_are_down"],
)
async def test_policy_attacks_a_downed_target_only_when_no_other_is_up(
    arena: Arena, downed: list[str], target: str
) -> None:
    state = _two_foes(arena)
    for creature_id in downed:
        state.creatures[creature_id].hp = 0
    choice = await _decide(state)
    assert isinstance(choice, AttackChoice)
    assert choice.target == target


@pytest.mark.asyncio
async def test_policy_looks_at_every_attack_for_a_standing_target(arena: Arena) -> None:
    # The scimitar reaches only the downed hero. The crossbow reaches the hero who is still up.
    members = [
        ("b", "bandit", "monster", "bandit", (3, 2)),
        ("a", "aria", "character", "aria", (4, 2)),
        ("a", "bram", "character", "aria", (9, 2)),
    ]
    state, _ = arena(ROWS, members, forced_rolls=[20, 1, 1])
    state.creatures["aria"].hp = 0
    choice = await _decide(state)
    assert choice == AttackChoice(attack="light_crossbow", target="bram")


REED_ROWS = ["############", "#..........#", "#,,........#", "#..........#", "############"]
KESTREL_IN_REEDS = [("a", "kestrel", "character", "kestrel", (1, 2)), ("b", "wolf", "monster", "wolf", (9, 2))]


@pytest.mark.asyncio
async def test_policy_hides_before_attacking_when_offered(arena: Arena) -> None:
    state, _ = arena(REED_ROWS, KESTREL_IN_REEDS, forced_rolls=HERO_FIRST)
    choice = await _decide(state)
    assert choice == SimpleChoice(type="hide", bonus=True)


@pytest.mark.asyncio
async def test_policy_does_not_hide_twice(arena: Arena) -> None:
    state, _ = arena(REED_ROWS, KESTREL_IN_REEDS, forced_rolls=[*HERO_FIRST, 20])  # the 20 is the Stealth roll
    state, _ = apply(state, SimpleChoice(type="hide", bonus=True))
    assert any(active.condition == "hidden" for active in state.creatures["kestrel"].conditions)
    choice = await _decide(state)
    assert isinstance(choice, MoveChoice)


@pytest.mark.asyncio
async def test_policy_attacks_instead_of_hiding_when_in_reach(arena: Arena) -> None:
    members = [("a", "kestrel", "character", "kestrel", (1, 2)), ("b", "wolf", "monster", "wolf", (2, 2))]
    state, _ = arena(REED_ROWS, members, forced_rolls=HERO_FIRST)
    assert isinstance(await _decide(state), AttackChoice)


@pytest.mark.asyncio
async def test_policy_without_cunning_action_moves_instead_of_hiding(arena: Arena) -> None:
    members = [("a", "wolf", "monster", "wolf", (1, 2)), ("b", "hero", "character", "aria", (9, 2))]
    state, _ = arena(REED_ROWS, members, forced_rolls=HERO_FIRST)
    assert state.pending is not None
    assert any(isinstance(option, SimpleOption) and option.type == "hide" for option in state.pending.options)
    assert isinstance(await _decide(state), MoveChoice)


def _after_cast(state: GameState) -> GameState:
    state, _ = apply(state, CastChoice(spell=SPELL_ID, slot=1))
    return state


@pytest.mark.asyncio
async def test_basic_policy_attacks_with_commanded_summon(summoner: Summoner) -> None:
    state, _, _, _ = summoner(control="commanded", targetable=False)
    state.creatures["wolf"].position = (3, 1)  # next to the summon, out of reach of Wren
    choice = await _decide(_after_cast(state))
    assert isinstance(choice, SummonAttackChoice)
    assert (choice.summon, choice.target) == (f"wren.{SPELL_ID}.1", "wolf")


@pytest.mark.asyncio
async def test_basic_policy_moves_commanded_summon_toward_foes(summoner: Summoner) -> None:
    state, _, _, _ = summoner(control="commanded", targetable=False)
    state = _after_cast(state)
    wolf_at = state.creatures["wolf"].position
    start = state.creatures[f"wren.{SPELL_ID}.1"].position
    choice = await _decide(state)
    if isinstance(choice, MoveChoice):  # Wren walks first; then the summon is commanded
        state, _ = apply(state, choice)
        choice = await _decide(state)
    assert isinstance(choice, SummonMoveChoice)
    assert distance_ft(choice.to, wolf_at) < distance_ft(start, wolf_at)


@pytest.mark.asyncio
async def test_commanded_summon_commands_end_with_the_turn(summoner: Summoner) -> None:
    state, _, _, _ = summoner(control="commanded", targetable=False)
    state = _after_cast(state)
    for _ in range(12):  # the summon closes in by its speed; no endless commands
        assert state.pending is not None
        choice = await _decide(state)
        if isinstance(choice, SimpleChoice):
            assert choice.type == "end_turn"
            return
        state, _ = apply(state, choice)
    pytest.fail("the policy kept commanding the summon")


@pytest.mark.asyncio
async def test_familiar_policy_moves_or_ends_turn_when_it_cannot_attack(summoner: Summoner) -> None:
    state, _, _, _ = summoner(control="own_turn", monster="familiar_owl")
    summon_id = f"wren.{SPELL_ID}.1"
    state = _after_cast(state)
    state, _ = apply(state, SimpleChoice(type="end_turn"))  # Wren ends; the wolf may come before the familiar
    while state.pending is not None and state.pending.actor != summon_id:
        state, _ = apply(state, SimpleChoice(type="end_turn"))
    assert state.pending is not None
    assert not any(isinstance(option, AttackOption) for option in state.pending.options)
    choice = await _decide(state)
    assert isinstance(choice, MoveChoice | SimpleChoice)
    assert not isinstance(choice, AttackChoice)


def _next_wren_turn(state: GameState) -> GameState:
    state, _ = apply(state, SimpleChoice(type="end_turn"))
    while state.pending is not None and state.pending.actor != "wren":
        state, _ = apply(state, SimpleChoice(type="end_turn"))
    return state


@pytest.mark.asyncio
async def test_basic_policy_calls_a_summon_only_when_it_has_none(summoner: Summoner) -> None:
    state, _, _, _ = summoner(concentration=False, until={"type": "never"})
    assert await _decide(state) == CastChoice(spell=SPELL_ID, slot=1)
    state = _next_wren_turn(_after_cast(state))
    assert not isinstance(await _decide(state), CastChoice)


@pytest.mark.asyncio
async def test_basic_policy_skips_a_summon_while_concentrating(summoner: Summoner) -> None:
    state, _, _, _ = summoner()
    state.creatures["wren"].concentration = Concentration(spell="bless")
    assert not isinstance(await _decide(state), CastChoice)


@pytest.mark.asyncio
async def test_basic_policy_aims_a_summon_next_to_the_nearest_foe(summoner: Summoner) -> None:
    state, _, _, _ = summoner(target="cell")
    policy = BasicPolicy()
    view = party_view(state, "heroes")
    assert state.pending is not None
    choice = await policy.choose(view, state.pending)
    assert choice == CastChoice(spell=SPELL_ID, slot=1)
    state, _ = apply(state, choice)
    assert state.pending is not None
    assert state.pending.kind == "aim"
    assert await policy.choose(party_view(state, "heroes"), state.pending) == AimChoice(at=(4, 2))


@pytest.mark.asyncio
async def test_basic_policy_does_not_recast_a_summon_whose_aim_it_cancelled(summoner: Summoner) -> None:
    state, _, _, _ = summoner(target="cell")
    policy = BasicPolicy()
    assert state.pending is not None
    state, _ = apply(state, await policy.choose(party_view(state, "heroes"), state.pending))
    assert state.pending is not None
    view = party_view(state, "heroes")
    no_foes = view.model_copy(update={"creatures": [c for c in view.creatures if c.party == "heroes"]})
    cancel = await policy.choose(no_foes, state.pending)
    assert cancel == SimpleChoice(type="cancel")
    state, _ = apply(state, cancel)
    assert state.pending is not None
    assert not isinstance(await policy.choose(party_view(state, "heroes"), state.pending), CastChoice)
