from collections.abc import Callable

import pytest

from dnd.agents.brief import Persona, _cast_line, _condition_text, render_brief
from dnd.agents.candidates import candidate_cells
from dnd.agents.llm import SYSTEM_PROMPT_PATH
from dnd.content import ContentDB
from dnd.engine import apply, party_view
from dnd.engine.choices import AttackOption, CastChoice, CastOption, PendingChoice, UseOption
from dnd.engine.events import Event
from dnd.engine.state import ConditionEndPoint, GameState, Sighting
from dnd.engine.view import ConditionEnd
from tests.dnd.conftest import SPELL_ID, Summoner

Arena = Callable[..., tuple[GameState, list[Event]]]

WALLED_ROWS = ["#########", "#...#...#", "#...#...#", "#...#...#", "#########"]
ROWS = ["#########", "#.......#", "#.......#", "#.......#", "#########"]
BRUTE_HP = 77
BRUTE_AC = 23
PERSONA = Persona(name="Aria", tactics="Protect the weak")
MEMORY = ["wolf bit aria for 4", "aria missed wolf"]


def _brief(state: GameState, *, debug: bool = False, memory: list[str] | None = None) -> str:
    assert state.pending is not None
    actor = state.creatures[state.pending.actor]
    view = party_view(state, actor.party, debug=debug)
    candidates = candidate_cells(view, state.pending, actor.id)
    return render_brief(view, state.pending, actor.id, PERSONA, candidates, memory or [])


def test_brief_hides_enemy_details(arena: Arena, content: ContentDB) -> None:
    brute = content.monsters["bandit"].model_copy(update={"id": "brute", "hp": BRUTE_HP, "ac": BRUTE_AC})
    members = [("a", "hero", "character", "aria", (2, 2)), ("b", "brute", "monster", "brute", (4, 2))]
    state, _ = arena(ROWS, members, forced_rolls=[20, 1], monsters={"brute": brute})
    view = party_view(state, "a", debug=True)
    enemy = next(creature for creature in view.creatures if creature.id == "brute")
    assert enemy.details is not None
    assert enemy.details.hp == BRUTE_HP
    hero = state.creatures["hero"]
    brief = _brief(state, debug=True)
    assert str(BRUTE_HP) not in brief
    assert str(BRUTE_AC) not in brief
    assert f"HP: {hero.hp}/{hero.max_hp}" in brief
    assert "# Enemies you can see" in brief
    assert "brute" in brief


def test_brief_lists_candidates_and_memory(arena: Arena) -> None:
    members = [("a", "hero", "character", "aria", (2, 2)), ("b", "wolf", "monster", "wolf", (4, 2))]
    state, _ = arena(ROWS, members, forced_rolls=[20, 1])
    brief = _brief(state, memory=MEMORY)
    sections = ["# You", "# Allies", "# Enemies you can see", "# Options now", "# Where you can move"]
    sections.append("# What happened recently")
    positions = [brief.index(section) for section in sections]
    assert positions == sorted(positions)
    assert "Tactics: Protect the weak" in brief
    assert "P0 (2,2): 0 ft" in brief
    assert "stay" in brief
    assert "Movement: Move (up to 30 ft)" in brief
    assert "adjacent to wolf" in brief
    assert brief.index(MEMORY[0]) < brief.index(MEMORY[1])
    assert brief.rstrip().endswith("intent.")


def test_fogged_brief_omits_creatures_behind_walls(arena: Arena) -> None:
    members = [
        ("a", "hero", "character", "aria", (1, 2)),
        ("b", "wolf", "monster", "wolf", (2, 2)),
        ("b", "lurker", "monster", "bandit", (6, 2)),
    ]
    state, _ = arena(WALLED_ROWS, members, forced_rolls=[20, 1, 1])
    assert state.pending is not None
    assert state.pending.actor == "hero"
    brief = _brief(state)
    assert "wolf" in brief
    assert "lurker" not in brief
    assert "Bandit" not in brief


def test_brief_lists_last_seen_enemies(arena: Arena) -> None:
    members = [("a", "hero", "character", "aria", (1, 2)), ("b", "wolf", "monster", "wolf", (6, 2))]
    state, _ = arena(WALLED_ROWS, members, forced_rolls=[20, 1])
    state.sightings["a"] = [Sighting(creature="wolf", cell=(3, 1), round=3)]
    brief = _brief(state)
    assert "# Enemies last seen\n- wolf last seen at (3, 1) in round 3, 10 ft away\n" in brief
    assert brief.index("# Enemies you can see") < brief.index("# Enemies last seen") < brief.index("# Options now")


def test_brief_lists_cast_options(arena: Arena) -> None:
    members = [("a", "wren", "character", "wren", (2, 2)), ("b", "wolf", "monster", "wolf", (4, 2))]
    state, _ = arena(ROWS, members, forced_rolls=[20, 1])
    brief = _brief(state)
    assert "- cast fire_bolt" in brief
    assert "cantrip" in brief
    assert "one target from: wolf" in brief
    assert "- cast shatter (" in brief
    assert "sphere 10 ft, range 60 ft" in brief
    assert "slots 2" in brief
    assert "cone 15 ft" in brief
    assert "- cast misty_step" in brief
    assert "candidate cell id" in brief
    assert "- cast magic_missile" in brief
    assert "give exactly this many target ids (slot 1: 3, slot 2: 4), the same id may repeat" in brief


def test_multi_target_cantrip_line_gives_its_count() -> None:
    option = CastOption(
        label="Cast Twin Spark",
        cost="action",
        spell="twin_spark",
        level=0,
        target="creatures",
        targets=["wolf"],
        count={0: 2},
        range_ft=60,
    )
    assert "give exactly this many target ids (cantrip: 2)" in _cast_line(option)


IONE = ("a", "ione", "character", "ione", (2, 2))
ARIA = ("a", "aria", "character", "aria", (3, 2))
GHOUL = ("b", "ghoul", "monster", "ghoul", (6, 2))


def test_brief_shows_own_concentration_and_condition_ends(arena: Arena) -> None:
    state, _ = arena(ROWS, [IONE, ARIA, GHOUL], forced_rolls=[20, 1, 1])
    state, _ = apply(state, CastChoice(spell="bless", slot=1, targets=["ione", "aria"]))
    brief = _brief(state)
    assert "Concentrating: bless (ends round 11)" in brief
    assert "Conditions: blessed until the start of ione's turn in round 11" in brief
    (aria_line,) = [line for line in brief.splitlines() if line.startswith("- aria ")]
    assert "conditions: blessed," in aria_line  # allies show ids only, no end round


@pytest.mark.parametrize(
    ("ends", "expected"),
    [
        ([], "held"),
        ([ConditionEnd(condition="held", end=None, concentration=False)], "held"),  # blanked: an enemy applied it
        (
            [ConditionEnd(condition="held", end=ConditionEndPoint(of="ione", at="end", round=5), concentration=True)],
            "held until the end of ione's turn in round 5",
        ),
    ],
    ids=["no_entry", "blanked", "known"],
)
def test_condition_text_shows_what_is_known(ends: list[ConditionEnd], expected: str) -> None:
    assert _condition_text("held", ends) == expected


def _cast_option(**fields: object) -> CastOption:
    base = {"label": "Cast", "cost": "action", "spell": "spell", "level": 1, "slots": [1, 2], "range_ft": 30}
    return CastOption.model_validate({**base, **fields})


@pytest.mark.parametrize(
    ("option", "expected"),
    [
        (
            _cast_option(target="creature", targets=["aria"], effect="heal"),
            "one ally from: aria",
        ),
        (
            _cast_option(target="creature", targets=["ghoul"], effect="damage"),
            "one target from: ghoul",
        ),
        (
            _cast_option(
                target="creatures", targets=["ione", "aria"], count={1: 3, 2: 4}, distinct=True, effect="buff"
            ),
            "give 1 to N distinct target ids (slot 1: 3, slot 2: 4), ally from: ione, aria",
        ),
        (
            _cast_option(
                target="creature",
                targets=["aria"],
                cures={"aria": ["paralyzed", "poisoned"]},
                effect="cure",
            ),
            "cures: aria: paralyzed, poisoned; give condition = one of them",
        ),
    ],
)
def test_cast_line_for_cleric_spells(option: CastOption, expected: str) -> None:
    assert expected in _cast_line(option)


def test_brief_shows_the_cost_of_a_use_option_unless_it_is_an_action(arena: Arena) -> None:
    members = [("a", "torva", "character", "torva", (2, 2)), ("b", "wolf", "monster", "wolf", (3, 2))]
    state, _ = arena(ROWS, members, forced_rolls=[20, 1])
    reckless = UseOption(label="Reckless Attack", cost="free", action="reckless_attack", targets=["torva"])
    potion = UseOption(label="Potion", cost="action", action="potion", targets=["torva"])
    state.pending = PendingChoice(actor="torva", kind="turn", options=[reckless, potion])
    lines = _brief(state).splitlines()
    assert "- use reckless_attack (Reckless Attack, free) on: torva" in lines
    assert "- use potion (Potion) on: torva" in lines


def test_brief_marks_the_bonus_attack(arena: Arena) -> None:
    members = [("a", "torva", "character", "torva", (2, 2)), ("b", "wolf", "monster", "wolf", (3, 2))]
    state, _ = arena(ROWS, members, forced_rolls=[20, 1])
    extra = AttackOption(label="Bonus attack with Greataxe", cost="bonus_action", attack="greataxe", targets=["wolf"])
    state.pending = PendingChoice(actor="torva", kind="turn", options=[extra])
    (extra_line,) = [line for line in _brief(state).splitlines() if "(Bonus attack with Greataxe" in line]
    assert "(Bonus attack with Greataxe, bonus action) on: wolf" in extra_line


def test_brief_lists_ability_descriptions(arena: Arena) -> None:
    members = [("a", "hero", "character", "torva", (2, 2)), ("b", "wolf", "monster", "wolf", (4, 2))]
    state, _ = arena(ROWS, members, forced_rolls=[20, 1])
    brief = _brief(state)
    assert "Abilities:" in brief
    assert "- rage (Rage):" in brief


def test_brief_lists_hide_with_its_cost(arena: Arena) -> None:
    rows = ["############", "#..........#", "#,,........#", "#..........#", "############"]
    members = [("a", "kestrel", "character", "kestrel", (1, 2)), ("b", "wolf", "monster", "wolf", (9, 2))]
    state, _ = arena(rows, members, forced_rolls=[20, 1])
    text = _brief(state)
    assert "- hide (Hide)" in text
    assert "- hide (Hide (bonus action)); set bonus = true" in text


def test_system_prompt_explains_hidden_creatures() -> None:
    prompt = SYSTEM_PROMPT_PATH.read_text(encoding="utf-8")
    assert "A hidden creature cannot be seen or targeted." in prompt


def test_brief_lists_commanded_summon_options(summoner: Summoner) -> None:
    state, _, _, _ = summoner(control="commanded", targetable=False)
    state.creatures["wolf"].position = (3, 1)
    state, _ = apply(state, CastChoice(spell=SPELL_ID, slot=1))
    text = _brief(state)
    summon_id = f"wren.{SPELL_ID}.1"
    assert (
        f"- your summon {summon_id} can attack with bite (bonus action, once per turn; not a plan step) on: wolf"
        in text
    )
    assert f"- your summon {summon_id} can move (bonus action, once per turn; not a plan step) to one of" in text


@pytest.mark.parametrize(("monster_id", "expected"), [("owlbear", True), ("wolf", False)])
def test_brief_tells_a_multiattack_monster_its_swings(arena: Arena, monster_id: str, expected: bool) -> None:
    members = [("a", "hero", "character", "aria", (2, 2)), ("b", "foe", "monster", monster_id, (4, 2))]
    state, _ = arena(ROWS, members, forced_rolls=[1, 20])
    assert ("Attacks per Attack action: 2" in _brief(state)) is expected
