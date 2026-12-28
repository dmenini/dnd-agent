"""Build a new game from content."""

from collections import Counter
from collections.abc import Iterable, Sequence

from dnd.content import (
    BonusSimpleType,
    CharacterDef,
    ContentDB,
    EncounterDef,
    FeatureDef,
    MemberDef,
    MonsterDef,
    ResourceDef,
)
from dnd.content.schema.effects import summon_effects
from dnd.engine.abilities import ability_mod, proficiency_bonus, spell_bonuses
from dnd.engine.dice import Dice
from dnd.engine.events import Event, InitiativeEntry, InitiativeRolled
from dnd.engine.expressions import evaluate
from dnd.engine.geometry import GridMap
from dnd.engine.state import Creature, GameState, SourcedRule, SourcedTrigger
from dnd.engine.turns import start_turn


def new_game(
    content: ContentDB,
    encounter: EncounterDef | str,
    seed: int,
    *,
    forced_rolls: Sequence[int] = (),
) -> tuple[GameState, list[Event]]:
    encounter_def = content.encounters[encounter] if isinstance(encounter, str) else encounter
    dice = Dice(seed=seed, forced=list(forced_rolls))
    monster_names = [
        content.monsters[member.ref].name
        for party in encounter_def.parties
        for member in party.members
        if member.kind == "monster"
    ]
    name_counts = Counter(monster_names)
    next_number: dict[str, int] = {}
    creatures: dict[str, Creature] = {}
    for party in encounter_def.parties:
        for member in party.members:
            creature = _build_creature(content, member, party.id)
            if creature.kind == "monster" and name_counts[creature.name] > 1:
                next_number[creature.name] = next_number.get(creature.name, 0) + 1
                creature = creature.model_copy(update={"name": f"{creature.name} {next_number[creature.name]}"})
            creatures[member.id] = creature

    entries = []
    for member_order, creature in enumerate(creatures.values()):
        roll = dice.d20("normal").kept
        total = roll + ability_mod(creature.abilities["dex"])
        entries.append((total, creature.abilities["dex"], member_order, creature.id, roll))
    entries.sort(key=lambda entry: (-entry[0], -entry[1], entry[2]))

    built = GameState(
        encounter=encounter_def.id,
        content_version=content.version,
        seed=seed,
        dice=dice,
        grid=GridMap.from_rows(content.maps[encounter_def.map].rows),
        round=1,
        turn_order=[entry[3] for entry in entries],
        turn_index=0,
        creatures=creatures,
        parties={party.id: party.name for party in encounter_def.parties},
        conditions=dict(content.conditions),
        consumables=dict(content.consumables),
        pending=None,
        disengage_after_rounds=encounter_def.disengage_after_rounds,
        summon_defs=_summon_defs(content, creatures.values()),
    )
    # Rebuild from plain data once per game: deep copies share content defs, so this keeps a game from sharing them
    # with the content.
    state = GameState.model_validate(built.model_dump())
    events: list[Event] = [
        InitiativeRolled(order=[InitiativeEntry(actor=entry[3], roll=entry[4], total=entry[0]) for entry in entries])
    ]
    start_turn(state, events)
    return state, events


def _summon_defs(content: ContentDB, creatures: Iterable[Creature]) -> dict[str, MonsterDef]:
    """Copy the stat block of every monster that a creature's spells can summon."""
    spells = [spell for creature in creatures for spell in creature.spells]
    monster_ids = {summon.monster for spell in spells for summon in summon_effects(spell.effects)}
    return {monster_id: content.monsters[monster_id] for monster_id in sorted(monster_ids)}


def _build_creature(content: ContentDB, member: MemberDef, party_id: str) -> Creature:
    if member.kind == "character":
        return _build_character(content, member, party_id)
    return _build_monster(content.monsters[member.ref], member, party_id)


def _selected_features(features: list[FeatureDef], level: int, choices: dict[str, str]) -> list[tuple[str, FeatureDef]]:
    """Return (source id, feature) pairs; a feature with options also yields its chosen option.

    A selected feature drops the feature it `replaces`.
    """
    selected: list[tuple[str, FeatureDef]] = []
    for feature in features:
        if feature.level > level:
            continue
        selected.append((feature.id, feature))
        if feature.options:
            chosen = choices.get(feature.id)
            selected.extend((option.id, option) for option in feature.options if option.id == chosen)
    replaced = {feature.replaces for _, feature in selected if feature.replaces is not None}
    return [(source, feature) for source, feature in selected if feature.id not in replaced]


def _build_character(content: ContentDB, member: MemberDef, party_id: str) -> Creature:
    definition: CharacterDef = content.characters[member.ref]
    class_def = content.classes[definition.class_id]
    features = list(class_def.features)
    if definition.subclass_id is not None:
        features.extend(content.subclasses[definition.subclass_id].features)
    selected = _selected_features(features, definition.level, definition.choices)

    bonus = proficiency_bonus(definition.level)
    spellcasting = class_def.spellcasting
    casting_mod = None if spellcasting is None else ability_mod(definition.abilities[spellcasting.ability])
    spell_attack, spell_dc = spell_bonuses(bonus, casting_mod)
    variables = {
        "level": definition.level,
        "proficiency_bonus": bonus,
        "spell_attack": spell_attack,
        "spell_dc": spell_dc,
        "spell_level": 0,
        "damage": 0,
    }
    variables.update({f"{ability}_mod": ability_mod(score) for ability, score in definition.abilities.items()})
    con_mod = variables["con_mod"]
    max_hp = class_def.hit_die + con_mod + (definition.level - 1) * (class_def.hit_die // 2 + 1 + con_mod)

    rules = [SourcedRule(source=source, rule=rule) for source, feature in selected for rule in feature.rules]
    triggers = [
        SourcedTrigger(source=source, trigger=trigger) for source, feature in selected for trigger in feature.triggers
    ]
    actions = [action for _, feature in selected for action in feature.actions]
    reckless_condition = next((feature.reckless_attack for _, feature in selected if feature.reckless_attack), None)
    bonus_simple_actions: list[BonusSimpleType] = list(
        dict.fromkeys(action for _, feature in selected for action in feature.bonus_actions)
    )
    resource_defs: list[ResourceDef] = [resource for _, feature in selected for resource in feature.resources]
    actions.extend(
        content.consumables[item_id].use.model_copy(update={"id": item_id})
        for item_id, count in definition.items.items()
        if count > 0
    )
    resources = {resource.id: evaluate(resource.max, variables).total for resource in resource_defs}
    if spellcasting is not None:
        slots = spellcasting.slots.get(definition.level, [])
        resources.update({f"spell_slot_{level}": count for level, count in enumerate(slots, start=1) if count})
    return Creature(
        id=member.id,
        name=definition.name,
        party=party_id,
        kind="character",
        creature_type="humanoid",
        ref=definition.id,
        level=definition.level,
        abilities=definition.abilities,
        proficiency_bonus=bonus,
        saves=list(class_def.saves),
        skills=list(dict.fromkeys([*class_def.skills, *definition.skills])),
        expertise=list(definition.expertise),
        max_hp=max_hp,
        hp=max_hp,
        speed_ft=definition.speed_ft,
        position=member.at,
        base_ac=None,
        armor=content.armor[definition.armor] if definition.armor else None,
        shield=content.armor[definition.shield] if definition.shield else None,
        weapons=[content.weapons[weapon_id] for weapon_id in definition.weapons],
        weapon_proficiencies=list(class_def.weapon_proficiencies),
        armor_proficiencies=list(class_def.armor_proficiencies),
        attacks=[],
        rules=rules,
        triggers=triggers,
        actions=actions,
        resources=resources,
        max_resources=dict(resources),
        items=dict(definition.items),
        spells=[content.spells[spell_id] for spell_id in definition.spells],
        spell_ability=None if spellcasting is None else spellcasting.ability,
        resistances=[],
        immunities=[],
        vulnerabilities=[],
        reckless_condition=reckless_condition,
        bonus_simple_actions=bonus_simple_actions,
    )


def _build_monster(definition: MonsterDef, member: MemberDef, party_id: str) -> Creature:
    return Creature(
        id=member.id,
        name=definition.name,
        party=party_id,
        kind="monster",
        creature_type=definition.creature_type,
        ref=definition.id,
        level=0,
        abilities=definition.abilities,
        proficiency_bonus=definition.proficiency_bonus,
        saves=list(definition.saves),
        skills=list(definition.skills),
        expertise=[],
        max_hp=definition.hp,
        hp=definition.hp,
        speed_ft=definition.speed_ft,
        position=member.at,
        base_ac=definition.ac,
        armor=None,
        shield=None,
        weapons=[],
        weapon_proficiencies=[],
        armor_proficiencies=[],
        attacks=list(definition.attacks),
        rules=[SourcedRule(source=trait.id, rule=rule) for trait in definition.traits for rule in trait.rules],
        triggers=[
            SourcedTrigger(source=trait.id, trigger=trigger)
            for trait in definition.traits
            for trigger in trait.triggers
        ],
        actions=[],
        resources={},
        items={},
        resistances=list(definition.resistances),
        immunities=list(definition.immunities),
        vulnerabilities=list(definition.vulnerabilities),
    )
