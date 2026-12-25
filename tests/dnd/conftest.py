import pytest

from dnd.content import ContentDB, default_content


@pytest.fixture
def content() -> ContentDB:
    return default_content()
