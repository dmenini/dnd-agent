"""One-off import of SRD 2024 monster stat blocks into `MonsterDef` YAML.

Source: https://github.com/5e-bits/5e-database (`src/2024/en/5e-SRD-Monsters.json`).
SRD content is CC-BY-4.0; see NOTICE.md. Run once, then finish the output by hand (tactics, traits, riders);
do not re-run over hand-edited YAML.
"""

import argparse
import copy
import json
import re
from pathlib import Path
from typing import Any, get_args

import yaml

from dnd.content.schema.common import CreatureType, DamageType
from dnd.content.schema.creatures import MonsterDef

NUMBER_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4}
ATTACK_START = re.compile(
    r"^(Melee or Ranged|Melee|Ranged) Attack Roll: \+(\d+), (.+?)\. Hit: [^()]*\(([^)]*)\) (\w+) damage\.(.*)$"
)
REACH = re.compile(r"reach (\d+) ft")
RANGE = re.compile(r"range (\d+)(?:/(\d+))? ft")
SWINGS = r"(one|two|three|four) (?:[A-Z]\w*(?: [A-Z]\w*)* )?attacks?"
SWING_CLAUSE = re.compile(SWINGS)
MULTIATTACK = re.compile(rf"^The [\w ]+? makes {SWINGS}(?:(?:,| and) {SWINGS})*(?:, using [\w ,]+ in any combination)?\.$")
UNSUPPORTED_ACTION_KINDS = ("reactions", "legendary_actions")
KNOWN_TRAITS: dict[str, dict[str, Any]] = {
    "Pack Tactics": {
        "id": "pack_tactics",
        "name": "Pack Tactics",
        "description": "Advantage on attack rolls against a creature if an ally is within 5 ft of it.",
        "rules": [{"affects": "attack_roll", "advantage": True, "when": {"type": "ally_adjacent_to_target"}}],
    },
    "Nimble Escape": {
        "id": "nimble_escape",
        "name": "Nimble Escape",
        "description": "Take the Disengage or Hide action as a bonus action.",
        "bonus_actions": ["disengage", "hide"],
    },
}
SKILL_PREFIX = "skill-"
SAVE_PREFIX = "saving-throw-"


class Unsupported(Exception):
    """The monster or action cannot be imported without a hand edit."""


def parse_attack(action: dict[str, Any]) -> dict[str, Any] | None:
    """An `AttackDef` dict for a plain attack roll action, `None` for any other action; riders raise."""
    found = ATTACK_START.match(action.get("desc", ""))
    if found is None or "attack_bonus" not in action:
        return None
    form, _, geometry, _, _, rest = found.groups()
    if rest.strip() or len(action.get("damage", [])) != 1:
        msg = f"{action['name']}: needs a hand edit (rider or extra damage)"
        raise Unsupported(msg)
    damage = action["damage"][0]
    parsed: dict[str, Any] = {
        "id": re.sub(r"\W+", "_", action["name"].lower()).strip("_"),
        "name": action["name"],
        "kind": "ranged" if form == "Ranged" else "melee",
        "to_hit": action["attack_bonus"],
        "damage": damage["damage_dice"].replace(" ", ""),
        "damage_type": damage["damage_type"]["index"],
    }
    if parsed["kind"] == "melee":
        reach = REACH.search(geometry)
        parsed["reach_ft"] = int(reach.group(1)) if reach else 5
    else:
        spread = RANGE.search(geometry)
        if spread is None:
            msg = f"{action['name']}: no range"
            raise Unsupported(msg)
        parsed["normal_range_ft"] = int(spread.group(1))
        parsed["long_range_ft"] = int(spread.group(2) or spread.group(1))
    return parsed


def _damage_types(raw: dict[str, Any], key: str) -> list[str]:
    values = raw.get(key, [])
    unknown = [value for value in values if value not in get_args(DamageType)]
    if unknown:
        msg = f"{key}: {unknown[0]}"
        raise Unsupported(msg)
    return list(values)


def convert_monster(raw: dict[str, Any]) -> dict[str, Any]:
    """A `MonsterDef` dict for a monster made only of plain attacks and Multiattack; raise `Unsupported` otherwise."""
    if raw["type"] not in get_args(CreatureType):
        msg = f"creature type {raw['type']}"
        raise Unsupported(msg)
    traits: list[dict[str, Any]] = []
    for entry in [*raw.get("special_abilities", []), *raw.get("bonus_actions", [])]:
        if entry["name"] not in KNOWN_TRAITS:
            msg = f"trait {entry['name']} is not modelled"
            raise Unsupported(msg)
        traits.append(copy.deepcopy(KNOWN_TRAITS[entry["name"]]))
    for kind in UNSUPPORTED_ACTION_KINDS:
        if raw.get(kind):
            msg = f"has {kind.replace('_', ' ')}"
            raise Unsupported(msg)
    attacks: list[dict[str, Any]] = []
    swings = 1
    for action in raw.get("actions", []):
        if action["name"] == "Multiattack":
            found = MULTIATTACK.match(action["desc"])
            if found is None:
                msg = f"Multiattack text: {action['desc'][:60]}"
                raise Unsupported(msg)
            swings = sum(NUMBER_WORDS[word] for word in SWING_CLAUSE.findall(action["desc"].split(", using")[0]))
            continue
        parsed = parse_attack(action)
        if parsed is None:
            msg = f"action {action['name']} is not a plain attack"
            raise Unsupported(msg)
        attacks.append(parsed)
    if not attacks:
        msg = "no attacks"
        raise Unsupported(msg)
    indexes = [entry["proficiency"]["index"] for entry in raw.get("proficiencies", [])]
    walk = raw["speed"].get("walk", "0 ft.")
    converted: dict[str, Any] = {
        "id": raw["index"].replace("-", "_"),
        "name": raw["name"],
        "creature_type": raw["type"],
        "ac": raw["armor_class"][0]["value"],
        "hp": raw["hit_points"],
        "speed_ft": int(walk.split()[0]),
        "abilities": {
            "str": raw["strength"],
            "dex": raw["dexterity"],
            "con": raw["constitution"],
            "int": raw["intelligence"],
            "wis": raw["wisdom"],
            "cha": raw["charisma"],
        },  # fmt: skip
        "proficiency_bonus": raw["proficiency_bonus"],
        "saves": [index.removeprefix(SAVE_PREFIX) for index in indexes if index.startswith(SAVE_PREFIX)],
        "skills": [
            index.removeprefix(SKILL_PREFIX).replace("-", "_") for index in indexes if index.startswith(SKILL_PREFIX)
        ],
        "resistances": _damage_types(raw, "damage_resistances"),
        "immunities": _damage_types(raw, "damage_immunities"),
        "vulnerabilities": _damage_types(raw, "damage_vulnerabilities"),
        "attacks": attacks,
    }
    if swings > 1:
        converted["attacks_per_action"] = swings
    if traits:
        converted["traits"] = traits
    converted["tactics"] = ""
    return {key: value for key, value in converted.items() if value not in ([], "") or key == "tactics"}


def main(source: Path, ids: list[str], skip_ids: set[str]) -> tuple[str, list[tuple[str, str]]]:
    """YAML text for the converted monsters with `ids`, and the `(id, reason)` pairs that were skipped."""
    by_index = {monster["index"]: monster for monster in json.loads(source.read_text())}
    converted: list[dict[str, Any]] = []
    skipped: list[tuple[str, str]] = []
    for index in ids:
        if index.replace("-", "_") in skip_ids or index in skip_ids:
            skipped.append((index, "already hand-written"))
            continue
        try:
            monster = convert_monster(by_index[index])
            MonsterDef.model_validate(monster)
        except KeyError:
            skipped.append((index, "not in the source"))
        except Unsupported as reason:
            skipped.append((index, str(reason)))
        else:
            converted.append(monster)
    return yaml.safe_dump(converted, sort_keys=False, default_flow_style=False, width=120), skipped


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--ids", nargs="+", required=True)
    parser.add_argument("--existing", type=Path, default=Path("dnd/content/data/monsters.yaml"))
    arguments = parser.parse_args()
    known = {entry["id"] for entry in yaml.safe_load(arguments.existing.read_text())}
    text, skipped = main(arguments.source, arguments.ids, known)
    arguments.out.write_text(text)
    for skipped_id, reason in skipped:
        print(f"skipped {skipped_id}: {reason}")  # noqa: T201
