import ast
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]


def _file_imports(source_file: Path, root: Path) -> set[str]:
    package_parts = source_file.relative_to(root).with_suffix("").parts[:-1]
    modules: set[str] = set()
    for node in ast.walk(ast.parse(source_file.read_text())):
        if isinstance(node, ast.Import):
            modules.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            base_parts = package_parts[: len(package_parts) - (node.level - 1)] if node.level else ()
            module = ".".join([*base_parts, *([node.module] if node.module else [])])
            modules.add(module)
            modules.update(f"{module}.{alias.name}" for alias in node.names)
    return modules


def _imported_modules(package_directory: Path, root: Path) -> set[str]:
    assert package_directory.is_dir(), f"{package_directory} does not exist"
    return {module for source_file in package_directory.rglob("*.py") for module in _file_imports(source_file, root)}


def _violations(imported: set[str], forbidden: tuple[str, ...]) -> set[str]:
    return {name for name in imported for banned in forbidden if name == banned or name.startswith(f"{banned}.")}


@pytest.mark.parametrize(
    ("package", "forbidden"),
    [
        ("dnd/engine", ("dnd.agents", "dnd.server", "agent")),
        ("dnd/content", ("dnd.engine", "dnd.agents", "dnd.server", "agent")),
        ("dnd/agents", ("dnd.server", "agent")),
        ("dnd/server", ("agent",)),
    ],
)
def test_package_does_not_import(package: str, forbidden: tuple[str, ...]) -> None:
    assert not _violations(_imported_modules(REPO_ROOT / package, REPO_ROOT), forbidden)


def test_only_llm_module_and_dm_package_import_strands() -> None:
    importers = {
        source_file.relative_to(REPO_ROOT).as_posix()
        for source_file in (REPO_ROOT / "dnd").rglob("*.py")
        if _violations(_file_imports(source_file, REPO_ROOT), ("strands",))
    }
    assert "dnd/agents/llm.py" in importers
    assert all(path == "dnd/agents/llm.py" or path.startswith("dnd/agents/dm/") for path in importers)


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("from dnd import server", "dnd.server"),
        ("from ..agents import x", "dnd.agents.x"),
        ("from . import sibling", "dnd.engine.sibling"),
        ("import agent.models", "agent.models"),
    ],
)
def test_checker_catches_bypasses(tmp_path: Path, source: str, expected: str) -> None:
    package = tmp_path / "dnd" / "engine"
    package.mkdir(parents=True)
    (package / "module.py").write_text(source)
    assert expected in _imported_modules(package, tmp_path)


def test_checker_flags_forbidden_from_import(tmp_path: Path) -> None:
    package = tmp_path / "dnd" / "engine"
    package.mkdir(parents=True)
    (package / "module.py").write_text("from dnd import server")
    assert _violations(_imported_modules(package, tmp_path), ("dnd.server",)) == {"dnd.server"}


def test_checker_rejects_missing_directory(tmp_path: Path) -> None:
    with pytest.raises(AssertionError, match="does not exist"):
        _imported_modules(tmp_path / "missing", tmp_path)
