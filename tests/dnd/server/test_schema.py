import json
from typing import Any, get_args

import pytest

from dnd.server.protocol import ClientMessage, ServerMessage
from dnd.server.schema import SCHEMA_PATH, protocol_schema


def _literal_types(union: Any) -> set[str]:
    # `Annotated[A | B, Field(...)]`: the first arg is the `A | B` union, its args are the member models.
    members = get_args(get_args(union)[0])
    return {get_args(member.model_fields["type"].annotation)[0] for member in members}


def _message_definitions(schema: dict[str, Any], side: str) -> list[dict[str, Any]]:
    references = schema["properties"][side]["oneOf"]
    return [schema["$defs"][reference["$ref"].removeprefix("#/$defs/")] for reference in references]


def test_committed_schema_is_current() -> None:
    committed = json.loads(SCHEMA_PATH.read_text())
    assert committed == protocol_schema(), "client/src/protocol/schema.json is stale: run `make client-schema`"


@pytest.mark.parametrize(("side", "union", "count"), [("client", ClientMessage, 16), ("server", ServerMessage, 17)])
def test_every_message_type_is_in_the_schema(side: str, union: Any, count: int) -> None:
    definitions = _message_definitions(protocol_schema(), side)
    assert {definition["properties"]["type"]["const"] for definition in definitions} == _literal_types(union)
    assert len(definitions) == count
    assert all("type" in definition["required"] for definition in definitions)
