"""Fold the features of a creature (class features or monster traits) into what a `Creature` holds."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from dnd.content import ActionDef, FeatureDef
from dnd.content.schema.creatures import BonusSimpleType
from dnd.engine.expressions import evaluate
from dnd.engine.state import SourcedRule, SourcedTrigger


@dataclass(frozen=True)
class FeatureGrants:
    rules: list[SourcedRule]
    triggers: list[SourcedTrigger]
    actions: list[ActionDef]
    resources: dict[str, int]
    bonus_simple_actions: list[BonusSimpleType]


def fold_features(selected: Sequence[tuple[str, FeatureDef]], variables: Mapping[str, int]) -> FeatureGrants:
    """Collect what the (source id, feature) pairs grant. Resource maxima are evaluated with `variables`."""
    return FeatureGrants(
        rules=[SourcedRule(source=source, rule=rule) for source, feature in selected for rule in feature.rules],
        triggers=[
            SourcedTrigger(source=source, trigger=trigger)
            for source, feature in selected
            for trigger in feature.triggers
        ],
        actions=[action for _, feature in selected for action in feature.actions],
        resources={
            resource.id: evaluate(resource.max, variables).total
            for _, feature in selected
            for resource in feature.resources
        },
        bonus_simple_actions=list(dict.fromkeys(action for _, feature in selected for action in feature.bonus_actions)),
    )
