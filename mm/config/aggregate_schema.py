"""JSON Schema for aggregate report configuration files."""

from __future__ import annotations

from typing import Any

AGGREGATE_CONFIG_SCHEMA: dict[str, Any] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "type": "object",
    "required": ["id", "title", "reports"],
    "additionalProperties": False,
    "properties": {
        "id": {
            "type": "string",
            "pattern": "^[a-z0-9](?:[a-z0-9-]*[a-z0-9])?$",
        },
        "title": {"type": "string", "minLength": 1},
        "reports": {
            "type": "array",
            "minItems": 1,
            "items": {
                "type": "object",
                "required": ["event_id", "activity_id"],
                "additionalProperties": False,
                "properties": {
                    "event_id": {"type": "string", "minLength": 1},
                    "activity_id": {"type": "string", "minLength": 1},
                },
            },
        },
    },
}
