import pytest

from dnd.content import ContentDB
from dnd.engine import apply, new_game, party_view
from dnd.engine.choices import AimChoice, CastChoice, MoveChoice, SimpleChoice, UseChoice
from dnd.engine.durations import end_concentration
from dnd.engine.events import Event, Healed
from dnd.engine.state import ActiveCondition, Concentration, GameState
from dnd.engine.stealth import can_hide
from tests.dnd.conftest import SPELL_ID, Summoner
from tests.dnd.engine.conftest import Hider

CLERIC_FIRST = [20, 15, 5, 4, 3]  # maren, wren, bandit_1, bandit_2, wolf_1
NEXT_TO_BANDIT = (11, 4)
WEAPON = "maren.spiritual_weapon.1"
SUMMON = f"wren.{SPELL_ID}.1"
NEVER_FOUND_DC = 100


def _trial(content: ContentDB) -> GameState:
    state, _ = new_game(content, "summoner_trial", 1, forced_rolls=CLERIC_FIRST)
    return state


def test_preserve_life_skips_a_non_targetable_summon(content: ContentDB) -> None:
    state = _trial(content)
    state, _ = apply(state, CastChoice(spell="spiritual_weapon", slot=2))
    state, _ = apply(state, AimChoice(at=NEXT_TO_BANDIT))
    state.creatures["maren"].hp = 1
    weapon = state.creatures[WEAPON]
    weapon.position = (3, 4)  # within 30 feet of Maren
    weapon.max_hp, weapon.hp = 10, 1  # hurt, so only the targetable rule keeps it out
    state, events = apply(state, UseChoice(action="preserve_life", target="maren"))
    assert [event.target for event in events if isinstance(event, Healed)] == ["maren"]
    assert state.creatures[WEAPON].hp == 1


def test_a_commanded_summon_takes_no_opportunity_attack(summoner: Summoner) -> None:
    state, _, _, _ = summoner(control="commanded")
    state, _ = apply(state, CastChoice(spell=SPELL_ID, slot=1))
    summon_at = state.creatures[SUMMON].position
    state.creatures["wolf"].position = (summon_at[0] + 1, summon_at[1])
    state, _ = apply(state, SimpleChoice(type="end_turn"))
    assert state.pending is not None
    assert state.pending.actor == "wolf"
    state, _ = apply(state, MoveChoice(to=(5, 3)))
    assert state.pending is not None
    assert (state.pending.actor, state.pending.kind) == ("wolf", "turn")
    assert state.creatures["wolf"].position == (5, 3)


def test_a_vanished_summon_drops_another_casters_concentration(content: ContentDB) -> None:
    state = _trial(content)
    state, _ = apply(state, CastChoice(spell="conjure_animals", slot=3))
    state, _ = apply(state, AimChoice(at=NEXT_TO_BANDIT))
    wolf = state.creatures["maren.conjure_animals.1"]
    state.creatures["wren"].concentration = Concentration(spell="bless")
    wolf.conditions.append(ActiveCondition(condition="blessed", source="bless", caster="wren", concentration=True))
    events: list[Event] = []
    end_concentration(state, state.creatures["maren"], "damage", events)
    assert wolf.gone
    assert wolf.conditions == []
    assert state.creatures["wren"].concentration is None


@pytest.mark.parametrize(
    ("owner_hidden", "debug", "owner"), [(False, False, "wren"), (True, False, None), (True, True, "wren")]
)
def test_summon_owner_is_shown_only_when_the_owner_is_known(
    summoner: Summoner, hidden: Hider, owner_hidden: bool, debug: bool, owner: str | None
) -> None:
    state, _, _, _ = summoner()
    state, _ = apply(state, CastChoice(spell=SPELL_ID, slot=1))
    if owner_hidden:
        hidden(state, "wren", NEVER_FOUND_DC)
    view = party_view(state, "foes", debug=debug)
    summon = next(creature for creature in view.creatures if creature.id == SUMMON)
    assert summon.summon_owner == owner


@pytest.mark.parametrize(("sees", "hides"), [(False, True), (True, False)])
def test_a_summon_that_does_not_see_does_not_watch_a_hider(summoner: Summoner, sees: bool, hides: bool) -> None:
    state, _, _, _ = summoner(control="commanded", sees=sees)
    state, _ = apply(state, CastChoice(spell=SPELL_ID, slot=1))
    state.creatures["wren"].hp = 0  # only the summon is left to watch
    assert can_hide(state, state.creatures["wolf"]) is hides
