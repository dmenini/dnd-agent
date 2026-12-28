from typing import Any

from dnd.agents.plan import AttackStep, SimpleStep, TurnPlan

PLAN_JSON = """
{
  "steps": [
    {"kind": "move", "cell": "P2"},
    {"kind": "attack", "attack": "longsword", "target": "goblin-1"},
    {"kind": "use", "action": "healing-potion", "target": "self"},
    {"kind": "simple", "type": "dodge"},
    {"kind": "end_turn"}
  ],
  "narration": "The goblin closes in and swings.",
  "intent": "pressure the fighter"
}
"""

UNSAFE_KEYS = ("prefixItems", "patternProperties")
STEP_KINDS = 6
SCHEMA_KEYS = ("type", "anyOf", "oneOf", "allOf", "$ref", "const", "enum")


def _schema_nodes(node: Any, path: str = "$") -> list[tuple[str, dict[str, Any]]]:
    if isinstance(node, list):
        return [found for index, item in enumerate(node) for found in _schema_nodes(item, f"{path}[{index}]")]
    if not isinstance(node, dict):
        return []
    found = [(path, node)]
    for key in ("properties", "$defs"):
        for name, child in node.get(key, {}).items():
            found += _schema_nodes(child, f"{path}.{key}.{name}")
    for key in ("anyOf", "oneOf", "allOf"):
        found += _schema_nodes(node.get(key, []), f"{path}.{key}")
    if "items" in node:
        found += _schema_nodes(node["items"], f"{path}.items")
    return found


def test_turn_plan_schema_is_native_output_safe() -> None:
    nodes = _schema_nodes(TurnPlan.model_json_schema())

    assert nodes
    for path, node in nodes:
        for key in UNSAFE_KEYS:
            assert key not in node, f"{path} uses {key}"
        if "additionalProperties" in node:
            assert node["additionalProperties"] is False, f"{path} allows extra keys"
        assert any(key in node for key in SCHEMA_KEYS), f"{path} has no concrete type"


def test_turn_plan_parses_llm_json() -> None:
    plan = TurnPlan.model_validate_json(PLAN_JSON)

    assert [step.kind for step in plan.steps] == ["move", "attack", "use", "simple", "end_turn"]
    attack_step, simple_step = plan.steps[1], plan.steps[3]
    assert isinstance(attack_step, AttackStep)
    assert isinstance(simple_step, SimpleStep)
    assert attack_step.attack == "longsword"
    assert simple_step.type == "dodge"
    assert plan.narration == "The goblin closes in and swings."
    assert plan.intent == "pressure the fighter"


def test_every_step_schema_requires_kind() -> None:
    definitions = TurnPlan.model_json_schema()["$defs"]
    steps = [name for name, definition in definitions.items() if "kind" in definition["properties"]]

    assert len(steps) == STEP_KINDS
    for name in steps:
        assert "kind" in definitions[name].get("required", []), f"{name} does not require kind"


def test_plan_accepts_hide_step() -> None:
    plan = TurnPlan.model_validate_json(
        '{"steps": [{"kind": "simple", "type": "hide", "cost": "bonus_action"}, {"kind": "end_turn"}],'
        ' "narration": "x"}'
    )
    assert plan.steps[0] == SimpleStep(type="hide", cost="bonus_action")
    assert SimpleStep(type="hide").cost is None
