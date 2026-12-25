import ast
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]


def _imported_modules(package_directory: Path) -> set[str]:
    modules: set[str] = set()
    for source_file in package_directory.rglob("*.py"):
        for node in ast.walk(ast.parse(source_file.read_text())):
            if isinstance(node, ast.Import):
                modules.update(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                modules.add(node.module)
    return modules


@pytest.mark.parametrize(
    ("package", "forbidden"),
    [
        ("dnd/engine", ("dnd.agents", "dnd.server", "agent")),
        ("dnd/content", ("dnd.engine", "dnd.agents", "dnd.server", "agent")),
        ("dnd/agents", ("dnd.server", "agent")),
    ],
)
def test_package_does_not_import(package: str, forbidden: tuple[str, ...]) -> None:
    imported = _imported_modules(REPO_ROOT / package)
    violations = {name for name in imported for banned in forbidden if name == banned or name.startswith(f"{banned}.")}
    assert not violations
