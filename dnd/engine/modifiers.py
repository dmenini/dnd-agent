"""The single modifier pipeline: every rule that changes a roll or a stat goes through `query`."""

from collections.abc import Iterable
from typing import Literal

from pydantic import BaseModel, ConfigDict

from dnd.content import Ability, DamageType, Expr, QueryKind, RollMode, Rule, Skill, SpellDef
from dnd.content.expressions import DICE_TERM
from dnd.engine.abilities import variables_for
from dnd.engine.events import Contribution
from dnd.engine.expressions import evaluate
from dnd.engine.predicates import condition_ids, evaluate_predicate
from dnd.engine.profiles import AttackProfile
from dnd.engine.state import Creature, GameState

AddMode = Literal["all", "constants", "none"]


def roll_mode(contributions: list[Contribution]) -> RollMode:
    """Advantage and disadvantage cancel each other, however many sources each has."""
    has_advantage = any(item.kind == "advantage" for item in contributions)
    has_disadvantage = any(item.kind == "disadvantage" for item in contributions)
    if has_advantage == has_disadvantage:
        return "normal"
    return "advantage" if has_advantage else "disadvantage"


class Query(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: QueryKind
    actor: str
    target: str | None = None
    source: str | None = None  # a saving throw's caster, for `source_visible`
    attack: AttackProfile | None = None
    ability: Ability | None = None
    skill: Skill | None = None
    spell: SpellDef | None = None
    spell_level: int = 0
    adds: AddMode = "all"  # previews roll no dice: "none" skips every add, "constants" skips only dice terms


class QueryResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    contributions: list[Contribution]
    add: int
    mode: RollMode
    set_value: int | None
    auto_fail: bool
    auto_crit: bool
    resist: list[DamageType]
    immune: list[DamageType]
    vulnerable: list[DamageType]


def _rules_of(state: GameState, creature: Creature) -> list[tuple[str, Rule]]:
    rules = [(sourced.source, sourced.rule) for sourced in creature.rules]
    for condition_id in condition_ids(state, creature):
        definition = state.conditions.get(condition_id)
        if definition is not None:
            rules.extend((condition_id, rule) for rule in definition.rules)
    return rules


def _union(groups: Iterable[list[DamageType]]) -> list[DamageType]:
    return list(dict.fromkeys(item for group in groups for item in group))


def query(state: GameState, request: Query) -> QueryResult:
    actor = state.creatures[request.actor]
    target = state.creatures[request.target] if request.target is not None else None
    save_source = state.creatures[request.source] if request.source is not None else None
    owners: list[tuple[Creature, str]] = [(actor, "self")]
    if target is not None:
        owners.append((target, "incoming"))

    contributions: list[Contribution] = []
    matched: list[Rule] = []
    for owner, scope in owners:
        rules = _rules_of(state, owner)
        if scope == "self" and request.attack is not None:
            rules.extend((request.attack.id, rule) for rule in request.attack.rules)
        for source, rule in rules:
            if rule.affects != request.kind or rule.scope != scope:
                continue
            if request.kind in ("saving_throw", "ability_check"):
                if rule.ability is not None and rule.ability != request.ability:
                    continue
                if rule.skill is not None and rule.skill != request.skill:
                    continue
            if rule.when is not None and not evaluate_predicate(
                state, rule.when, actor, target, request.attack, request.spell, save_source
            ):
                continue
            matched.append(rule)
            contributions.extend(_contributions(state, owner, source, rule, request.spell_level, adds=request.adds))

    set_values = [item.value for item in contributions if item.kind == "set" and item.value is not None]
    return QueryResult(
        contributions=contributions,
        add=sum(item.value or 0 for item in contributions if item.kind == "add"),
        mode=roll_mode(contributions),
        set_value=max(set_values) if set_values else None,
        auto_fail=any(item.kind == "auto_fail" for item in contributions),
        auto_crit=any(item.kind == "auto_crit" for item in contributions),
        resist=_union(rule.resist for rule in matched),
        immune=_union(rule.immune for rule in matched),
        vulnerable=_union(rule.vulnerable for rule in matched),
    )


def _add_applies(add: Expr, adds: AddMode) -> bool:
    if adds == "constants":
        return DICE_TERM.search(str(add)) is None
    return adds == "all"


def _contributions(
    state: GameState, owner: Creature, source: str, rule: Rule, spell_level: int, *, adds: AddMode = "all"
) -> list[Contribution]:
    found: list[Contribution] = []
    if rule.add is not None and _add_applies(rule.add, adds):
        evaluated = evaluate(rule.add, variables_for(owner, spell_level=spell_level), state.dice)
        found.append(Contribution(source=source, kind="add", value=evaluated.total, dice=evaluated.dice))
    if rule.advantage:
        found.append(Contribution(source=source, kind="advantage"))
    if rule.disadvantage:
        found.append(Contribution(source=source, kind="disadvantage"))
    if rule.set is not None:
        found.append(Contribution(source=source, kind="set", value=rule.set))
    if rule.auto_fail:
        found.append(Contribution(source=source, kind="auto_fail"))
    if rule.auto_crit:
        found.append(Contribution(source=source, kind="auto_crit"))
    return found
