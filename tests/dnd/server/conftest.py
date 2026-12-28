import pytest

from dnd.agents.resolver import KeywordTextResolver


@pytest.fixture
def keyword_resolver() -> KeywordTextResolver:
    """The text resolver for games whose tests do not care about typed text."""
    return KeywordTextResolver()
