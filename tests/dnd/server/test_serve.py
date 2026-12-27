import pytest

from dnd.server.serve import build_allowed_origins


@pytest.mark.parametrize(
    ("port", "extra_origins", "expected"),
    [
        (8000, [], {"http://127.0.0.1:8000", "http://localhost:8000"}),
        (
            8000,
            ["http://localhost:5173"],
            {"http://127.0.0.1:8000", "http://localhost:8000", "http://localhost:5173"},
        ),
    ],
)
def test_build_allowed_origins(port: int, extra_origins: list[str], expected: set[str]) -> None:
    assert build_allowed_origins(port, extra_origins) == expected
