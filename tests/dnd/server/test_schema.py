import json
from typing import Any, get_args

from dnd.server.protocol import ClientMessage, ServerMessage
from dnd.server.schema import SCHEMA_PATH, protocol_schema


def _literal_types(union: Any) -> set[str]:
    members = get_args(get_args(union)[0])
    return {get_args(member.model_fields["type"].annotation)[0] for member in members}


def _schema_types(schema: dict[str, Any]) -> set[str]:
    return {
        definition["properties"]["type"]["const"]
        for definition in schema["$defs"].values()
        if "const" in definition.get("properties", {}).get("type", {})
    }


def test_committed_schema_is_current() -> None:
    committed = json.loads(SCHEMA_PATH.read_text())
    assert committed == protocol_schema(), "client/src/protocol/schema.json is stale: run `make client-schema`"


def test_every_message_type_is_in_the_schema() -> None:
    client_types = _literal_types(ClientMessage)
    server_types = _literal_types(ServerMessage)
    assert len(client_types) == 8
    assert len(server_types) == 10
    assert {"events", "say"} <= client_types | server_types
    assert _schema_types(protocol_schema()) >= client_types | server_types
