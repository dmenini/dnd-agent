"""Loads content YAML files into a validated `ContentDB`."""

import re
from functools import cache
from pathlib import Path
from typing import Any

import yaml  # type: ignore[import-untyped]
from pydantic import BaseModel, ValidationError

from dnd.content.db import ContentDB, ContentError
from dnd.content.schema.conditions import ConditionDef
from dnd.content.schema.creatures import CharacterDef, ClassDef, MonsterDef, SubclassDef
from dnd.content.schema.encounters import EncounterDef, MapDef
from dnd.content.schema.items import ArmorDef, ConsumableDef, WeaponDef
from dnd.content.schema.spells import SpellDef

DEFAULT_CONTENT_DIRECTORY = Path(__file__).parent / "data"

FILE_MODELS: dict[str, type[BaseModel]] = {
    "weapons": WeaponDef,
    "armor": ArmorDef,
    "consumables": ConsumableDef,
    "conditions": ConditionDef,
    "spells": SpellDef,
    "monsters": MonsterDef,
    "characters": CharacterDef,
    "maps": MapDef,
    "encounters": EncounterDef,
}


class _ContentLoader(yaml.SafeLoader):
    """A safe loader with YAML 1.2 booleans: `on`, `off`, `yes` and `no` stay strings."""


_ContentLoader.yaml_implicit_resolvers = {
    first: [(tag, pattern) for tag, pattern in resolvers if tag != "tag:yaml.org,2002:bool"]
    for first, resolvers in yaml.SafeLoader.yaml_implicit_resolvers.items()
}
_ContentLoader.add_implicit_resolver(
    "tag:yaml.org,2002:bool", re.compile(r"^(?:true|false)$", re.IGNORECASE), list("tTfF")
)


def _load_yaml_text(text: str) -> Any:
    return yaml.load(text, Loader=_ContentLoader)  # noqa: S506  (safe subclass)


def _read_yaml(path: Path) -> Any:
    try:
        return _load_yaml_text(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as error:
        msg = f"{path.name}: invalid YAML: {error}"
        raise ContentError(msg) from error


def _build[T: BaseModel](model: type[T], raw: Any, path: Path) -> T:
    try:
        return model.model_validate(raw)
    except ValidationError as error:
        msg = f"{path.name}: {error}"
        raise ContentError(msg) from error


def _add[T: BaseModel](entries: dict[str, T], entry: T, path: Path) -> None:
    entry_id: str = entry.id  # type: ignore[attr-defined]
    if entry_id in entries:
        msg = f"{path.name}: duplicate id '{entry_id}'"
        raise ContentError(msg)
    entries[entry_id] = entry


def _load_list_file(path: Path, model: type[BaseModel], entries: dict[str, Any]) -> None:
    """Add the entries of one list file to `entries`; a duplicate id is an error, also across files."""
    raw = _read_yaml(path) or []
    if not isinstance(raw, list):
        msg = f"{path.name}: expected a list of entries"
        raise ContentError(msg)
    for item in raw:
        _add(entries, _build(model, item, path), path)


def _load_classes(directory: Path) -> tuple[dict[str, ClassDef], dict[str, SubclassDef]]:
    classes: dict[str, ClassDef] = {}
    subclasses: dict[str, SubclassDef] = {}
    for path in sorted((directory / "classes").glob("*.yaml")):
        raw = _read_yaml(path)
        if not isinstance(raw, dict) or set(raw) - {"class", "subclasses"} or "class" not in raw:
            msg = f"{path.name}: expected a mapping with 'class' and optional 'subclasses'"
            raise ContentError(msg)
        _add(classes, _build(ClassDef, raw["class"], path), path)
        for item in raw.get("subclasses") or []:
            _add(subclasses, _build(SubclassDef, item, path), path)
    return classes, subclasses


def load_content(directory: Path) -> ContentDB:
    """Read all YAML files under `directory`. A missing file is an empty collection."""
    collections: dict[str, Any] = {}
    for name, model in FILE_MODELS.items():
        entries: dict[str, Any] = {}
        for path in [directory / f"{name}.yaml", *sorted(directory.glob(f"{name}_*.yaml"))]:
            if path.exists():
                _load_list_file(path, model, entries)
        collections[name] = entries
    collections["classes"], collections["subclasses"] = _load_classes(directory)
    try:
        content = ContentDB(**collections)
    except ValidationError as error:
        raise ContentError(str(error)) from error
    content.validate_references()
    return content


@cache
def default_content() -> ContentDB:
    return load_content(DEFAULT_CONTENT_DIRECTORY)
