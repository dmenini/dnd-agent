"""Export the JSON schema of the wire protocol, so the client can generate its types."""

import json
from pathlib import Path
from typing import Any

from pydantic import BaseModel
from pydantic.json_schema import GenerateJsonSchema
from pydantic_core import core_schema

from dnd.server.protocol import ClientMessage, ServerMessage

SCHEMA_PATH = Path(__file__).resolve().parents[2] / "client" / "src" / "protocol" / "schema.json"


class _RequiredDefaultsSchema(GenerateJsonSchema):
    """Mark fields with a default (such as `type`) as required, since the server always sends them."""

    def field_is_required(
        self,
        field: core_schema.ModelField | core_schema.DataclassField | core_schema.TypedDictField,  # noqa: ARG002
        total: bool,  # noqa: ARG002, FBT001
    ) -> bool:
        return True


class _Protocol(BaseModel):
    client: ClientMessage
    server: ServerMessage


def protocol_schema() -> dict[str, Any]:
    return _Protocol.model_json_schema(mode="serialization", schema_generator=_RequiredDefaultsSchema)


def main() -> None:
    SCHEMA_PATH.parent.mkdir(parents=True, exist_ok=True)
    SCHEMA_PATH.write_text(json.dumps(protocol_schema(), indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
