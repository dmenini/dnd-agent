from collections.abc import Callable
from typing import Any

import pytest

from dnd.content import ContentDB, FeatureDef, default_content
from dnd.content.schema.predicates import AttackHit, AttackIsFinesseOrRanged, AttackRollMode, Predicate
from dnd.engine import apply
from dnd.engine.choices import AttackChoice, SimpleChoice
from dnd.engine.combat import resolve_attack
from dnd.engine.dice import RollMode
from dnd.engine.durations import add_condition
from dnd.engine.events import ConditionRemoved, DamageDealt, Event
from dnd.engine.predicates import RollOutcome, condition_ids, evaluate_predicate
from dnd.engine.profiles import AttackProfile, attack_profiles
from dnd.engine.state import ActiveCondition, GameState

Arena = Callable[..., tuple[GameState, list[Event]]]

ROWS = ["############", "#..........#", "#..........#", "############"]
WEAPONS = ["dagger", "scimitar", "greataxe", "light_crossbow"]
HIT = 15
MISS = 1
CRIT = 20
SNEAK_DIE = 4
WEAPON_DIE = 2
WOLF_HP = 80
ALLY_ADJACENT_TO_WOLF = (3, 2)
CLOSE_WOLF = (2, 1)
FAR_WOLF = (6, 1)
INITIATIVE_ALONE = [20, 1]
INITIATIVE_WITH_ALLY = [20, 1, 1]


def _when() -> dict[str, Any]:
    return {
        "type": "all",
        "of": [
            {"type": "attack_hit"},
            {"type": "attack_is_finesse_or_ranged"},
            {"type": "not", "of": {"type": "self_has_condition", "condition": "sneak_attacked"}},
            {
                "type": "any",
                "of": [
                    {"type": "attack_roll_mode", "mode": "advantage"},
                    {
                        "type": "all",
                        "of": [
                            {"type": "ally_adjacent_to_target"},
                            {"type": "not", "of": {"type": "attack_roll_mode", "mode": "disadvantage"}},
                        ],
                    },
                ],
            },
        ],
    }


def _sneak_feature(feature_id: str, level: int, dice: str, replaces: str | None = None) -> FeatureDef:
    # the marker goes on the rogue (target self), the damage on the victim (target other): two triggers share a filter
    marker = {
        "type": "apply_condition",
        "condition": "sneak_attacked",
        "until": {"type": "turn", "boundary": "start", "of": "caster"},
    }
    return FeatureDef.model_validate(
        {
            "id": feature_id,
            "name": feature_id,
            "description": "Extra damage once per turn.",
            "level": level,
            "replaces": replaces,
            "triggers": [
                {
                    "on": "made_attack",
                    "when": _when(),
                    "target": "other",
                    "effects": [{"type": "damage", "amount": dice, "damage_type": "weapon"}],
                },
                {"on": "made_attack", "when": _when(), "target": "self", "effects": [marker]},
            ],
        }
    )


@pytest.fixture
def content() -> ContentDB:
    base = default_content()
    features = [
        _sneak_feature("sneak_attack", 1, "1d6"),
        _sneak_feature("sneak_attack_2d6", 3, "2d6", replaces="sneak_attack"),
    ]
    sneaky = base.classes["fighter"].model_copy(update={"id": "sneaky", "features": features})
    characters = {}
    for weapon in WEAPONS:
        for level in (1, 3):
            name = f"scout{level}_{weapon}"
            characters[name] = base.characters["aria"].model_copy(
                update={
                    "id": name,
                    "class_id": "sneaky",
                    "subclass_id": None,
                    "level": level,
                    "abilities": {"str": 10, "dex": 16, "con": 14, "int": 8, "wis": 12, "cha": 10},
                    "armor": None,
                    "shield": None,
                    "weapons": [weapon],
                    "choices": {},
                }
            )
    return base.extend(classes={"sneaky": sneaky}, characters=characters)


@pytest.fixture
def make_game(arena: Arena) -> Callable[..., GameState]:
    def build(
        weapon: str = "dagger", *, level: int = 1, ally: bool = False, wolf_at: tuple[int, int] = CLOSE_WOLF
    ) -> GameState:
        members = [
            ("a", "scout", "character", f"scout{level}_{weapon}", (1, 1)),
            ("b", "wolf", "monster", "wolf", wolf_at),
        ]
        if ally:
            members.append(("a", "bram", "character", "bram", ALLY_ADJACENT_TO_WOLF))
        state, _ = arena(ROWS, members, forced_rolls=INITIATIVE_WITH_ALLY if ally else INITIATIVE_ALONE)
        assert state.current_actor.id == "scout"
        state.creatures["wolf"].hp = WOLF_HP
        return state

    return build


def _give_advantage(state: GameState) -> None:
    add_condition(state, state.creatures["wolf"], ActiveCondition(condition="reckless", source="test"), [])


def _give_disadvantage(state: GameState) -> None:
    add_condition(state, state.creatures["scout"], ActiveCondition(condition="poisoned", source="test"), [])


def _swing(state: GameState, weapon: str, rolls: list[int]) -> tuple[GameState, list[Event]]:
    state.dice.forced.extend(rolls)
    return apply(state, AttackChoice(attack=weapon, target="wolf"))


def _hits(events: list[Event]) -> list[DamageDealt]:
    return [event for event in events if isinstance(event, DamageDealt)]


def _profile(state: GameState, name: str = "dagger") -> AttackProfile:
    return next(profile for profile in attack_profiles(state.creatures["scout"]) if profile.id == name)


def _resolve(state: GameState, rolls: list[int]) -> list[DamageDealt]:
    state.dice.forced.extend(rolls)
    events: list[Event] = []
    resolve_attack(state, state.creatures["scout"], state.creatures["wolf"], _profile(state), events)
    return _hits(events)


ADVANTAGE_HIT = [HIT, HIT, SNEAK_DIE, WEAPON_DIE]
NORMAL_HIT = [HIT, SNEAK_DIE, WEAPON_DIE]


@pytest.mark.parametrize(
    ("weapon", "mode", "ally", "rolls", "expected_extra"),
    [
        ("dagger", "advantage", False, ADVANTAGE_HIT, True),
        ("dagger", "normal", True, NORMAL_HIT, True),
        ("dagger", "disadvantage", True, [HIT, HIT, SNEAK_DIE, WEAPON_DIE], False),
        ("dagger", "normal", False, NORMAL_HIT, False),
        ("dagger", "advantage", False, [MISS, MISS], False),
        ("greataxe", "advantage", False, ADVANTAGE_HIT, False),
        ("light_crossbow", "advantage", False, ADVANTAGE_HIT, True),
    ],
)
def test_sneak_attack_conditions(
    make_game: Callable[..., GameState], weapon: str, mode: RollMode, ally: bool, rolls: list[int], expected_extra: bool
) -> None:
    state = make_game(weapon, ally=ally, wolf_at=FAR_WOLF if weapon == "light_crossbow" else CLOSE_WOLF)
    if mode == "advantage":
        _give_advantage(state)
    if mode == "disadvantage":
        _give_disadvantage(state)
    state, events = _swing(state, weapon, rolls)
    damage = _hits(events)
    missed = rolls[0] == MISS
    assert len(damage) == (0 if missed else 1 + int(expected_extra))
    if expected_extra:
        assert damage[0].dice == [SNEAK_DIE]
        assert "sneak_attacked" in condition_ids(state, state.creatures["scout"])


def test_sneak_attack_once_per_turn(make_game: Callable[..., GameState]) -> None:
    state = make_game()
    _give_advantage(state)
    assert len(_resolve(state, ADVANTAGE_HIT)) == 2
    assert len(_resolve(state, [*ADVANTAGE_HIT[:2], WEAPON_DIE])) == 1
    state, _ = apply(state, SimpleChoice(type="end_turn"))
    assert state.current_actor.id == "wolf"
    state, _ = apply(state, SimpleChoice(type="end_turn"))
    assert state.current_actor.id == "scout"
    assert "sneak_attacked" not in condition_ids(state, state.creatures["scout"])
    assert len(_resolve(state, ADVANTAGE_HIT)) == 2


def test_sneak_attack_on_enemy_turn_counts_until_own_turn_starts(make_game: Callable[..., GameState]) -> None:
    state = make_game()
    _give_advantage(state)
    state, _ = apply(state, SimpleChoice(type="end_turn"))
    assert state.current_actor.id == "wolf"
    assert len(_resolve(state, ADVANTAGE_HIT)) == 2
    assert len(_resolve(state, [*ADVANTAGE_HIT[:2], WEAPON_DIE])) == 1
    state, events = apply(state, SimpleChoice(type="end_turn"))
    assert any(isinstance(event, ConditionRemoved) and event.condition == "sneak_attacked" for event in events)
    assert len(_resolve(state, ADVANTAGE_HIT)) == 2


@pytest.mark.parametrize(
    ("level", "dice"),
    [(1, [SNEAK_DIE]), (3, [SNEAK_DIE, SNEAK_DIE])],
)
def test_level_progression_replaces_lower_feature(
    make_game: Callable[..., GameState], level: int, dice: list[int]
) -> None:
    state = make_game(level=level)
    _give_advantage(state)
    damage = _resolve(state, [HIT, HIT, *dice, WEAPON_DIE])
    assert [event.dice for event in damage] == [dice, [WEAPON_DIE]]


def test_crit_doubles_sneak_dice(make_game: Callable[..., GameState]) -> None:
    state = make_game()
    _give_advantage(state)
    damage = _resolve(state, [CRIT, CRIT, 3, 5, 1, 1])
    assert damage[0].dice == [3, 5]


@pytest.mark.parametrize(("weapon", "damage_type"), [("dagger", "piercing"), ("scimitar", "slashing")])
def test_weapon_damage_type_follows_attack(make_game: Callable[..., GameState], weapon: str, damage_type: str) -> None:
    state = make_game(weapon)
    _give_advantage(state)
    state.dice.forced.extend(ADVANTAGE_HIT)
    events: list[Event] = []
    resolve_attack(state, state.creatures["scout"], state.creatures["wolf"], _profile(state, weapon), events)
    assert _hits(events)[0].damage_type == damage_type


def _ranged(profile: AttackProfile) -> AttackProfile:
    return profile.model_copy(update={"kind": "ranged", "weapon": None})


@pytest.mark.parametrize(
    ("predicate", "outcome", "expected"),
    [
        (AttackHit(type="attack_hit"), RollOutcome(mode="normal", hit=True, crit=False), True),
        (AttackHit(type="attack_hit"), RollOutcome(mode="normal", hit=False, crit=False), False),
        (AttackHit(type="attack_hit"), None, False),
        (
            AttackRollMode(type="attack_roll_mode", mode="advantage"),
            RollOutcome(mode="advantage", hit=True, crit=False),
            True,
        ),
        (
            AttackRollMode(type="attack_roll_mode", mode="advantage"),
            RollOutcome(mode="normal", hit=True, crit=False),
            False,
        ),
        (AttackRollMode(type="attack_roll_mode", mode="advantage"), None, False),
    ],
)
def test_outcome_predicates(
    make_game: Callable[..., GameState], predicate: Predicate, outcome: RollOutcome | None, expected: bool
) -> None:
    state = make_game()
    scout, wolf = state.creatures["scout"], state.creatures["wolf"]
    assert evaluate_predicate(state, predicate, scout, wolf, _profile(state), outcome=outcome) is expected


def test_finesse_or_ranged_predicate(make_game: Callable[..., GameState]) -> None:
    state = make_game()
    scout, wolf = state.creatures["scout"], state.creatures["wolf"]
    predicate = AttackIsFinesseOrRanged(type="attack_is_finesse_or_ranged")
    dagger = _profile(state)
    assert evaluate_predicate(state, predicate, scout, wolf, dagger)
    assert not evaluate_predicate(state, predicate, scout, wolf, None)
    assert not evaluate_predicate(state, predicate, scout, wolf, dagger.model_copy(update={"weapon": None}))
    assert evaluate_predicate(state, predicate, scout, wolf, _ranged(dagger))
    wolf_bite = attack_profiles(wolf)[0]
    assert not evaluate_predicate(state, predicate, wolf, scout, wolf_bite)
    assert evaluate_predicate(state, predicate, wolf, scout, _ranged(wolf_bite))


@pytest.mark.parametrize("feature_id", ["sneak_attack", "sneak_attack_2d6"])
def test_ranged_spell_attack_gets_no_sneak_dice(
    make_game: Callable[..., GameState], content: ContentDB, feature_id: str
) -> None:
    state = make_game()
    scout, wolf = state.creatures["scout"], state.creatures["wolf"]
    spell_attack = _ranged(_profile(state)).model_copy(update={"source": "spell"})
    weapon_attack = _ranged(_profile(state))
    rogue = content.classes["rogue"]
    feature = next(feature for feature in rogue.features if feature.id == feature_id)
    advantage = RollOutcome(mode="advantage", hit=True, crit=False)
    for trigger in feature.triggers:
        assert trigger.when is not None
        assert evaluate_predicate(state, trigger.when, scout, wolf, weapon_attack, outcome=advantage)
        assert not evaluate_predicate(state, trigger.when, scout, wolf, spell_attack, outcome=advantage)
