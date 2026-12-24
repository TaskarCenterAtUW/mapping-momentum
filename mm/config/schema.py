"""
mm.config.schema — JSON Schema definitions for Mapping Momentum config files.

This module is the canonical machine-readable schema for v1 configs.
All validation logic references these definitions; there is no second
authoritative source.

v1.1 adds quest_definition_url (required per workspace activity, enforced by
the loader), quest_definition_retrieval_date (optional metadata), report
(optional display overrides), and optional report media/content fields. v1.2
adds the optional event-level redact_note_content setting. v1.3 adds the
optional activity-level editors setting.
"""

import re
from typing import Any

# ---------------------------------------------------------------------------
# Slug pattern — activity.id and event.id must match this.
# Allowed: lowercase letters, digits, and hyphens.
# Must start and end with a letter or digit (no leading/trailing hyphens).
# ---------------------------------------------------------------------------
SLUG_PATTERN = re.compile(r"^[a-z0-9]([a-z0-9-]*[a-z0-9])?$")

# ---------------------------------------------------------------------------
# Supported schema versions and config types
# ---------------------------------------------------------------------------
SUPPORTED_SCHEMA_VERSIONS = {"1.1", "1.2", "1.3"}
SUPPORTED_CONFIG_TYPES = {"event"}  # v1 only; "project" is future

# ---------------------------------------------------------------------------
# Supported activity types (v1: workspace only)
# ---------------------------------------------------------------------------
SUPPORTED_ACTIVITY_TYPES = {"workspace"}  # "tasking_manager" is future

# ---------------------------------------------------------------------------
# Supported workspace environments and their credential env var names
# ---------------------------------------------------------------------------
SUPPORTED_ENVIRONMENTS = {"prod", "stage", "dev"}

# ---------------------------------------------------------------------------
# JSON Schema — top-level event config
# ---------------------------------------------------------------------------
TIME_WINDOW_SCHEMA: dict[str, Any] = {
    "type": "object",
    "required": ["start", "end"],
    "additionalProperties": False,
    "properties": {
        "start": {
            "type": "string",
            "description": "ISO 8601 UTC timestamp for the start of this window.",
        },
        "end": {
            "type": "string",
            "description": "ISO 8601 UTC timestamp for the end of this window.",
        },
    },
}

_EDITOR_NAMES_SCHEMA: dict[str, Any] = {
    "type": "array",
    "minItems": 1,
    "items": {"type": "string", "pattern": r"\S"},
}

EDITORS_SCHEMA: dict[str, Any] = {
    "type": "object",
    "description": (
        "Available in schema 1.3. Count only edits from the editors in 'allow',"
        " or all edits except those from the editors in 'disallow'. Names match"
        " the start of the changeset's created_by tag, ignoring case and any"
        " version that follows. 'AVIV ScoutRoute' also covers the other names"
        " the app records."
    ),
    "minProperties": 1,
    "maxProperties": 1,
    "additionalProperties": False,
    "properties": {
        "allow": _EDITOR_NAMES_SCHEMA,
        "disallow": _EDITOR_NAMES_SCHEMA,
    },
}

WORKSPACE_ACTIVITY_SCHEMA: dict[str, Any] = {
    "type": "object",
    "required": [
        "id",
        "type",
        "project_group_id",
        "workspace_id",
        "environment",
        "time_window",
    ],
    "additionalProperties": False,
    "properties": {
        "id": {
            "type": "string",
            "description": "Slug-safe activity identifier (used in output paths).",
        },
        "type": {
            "type": "string",
            "const": "workspace",
        },
        "label": {
            "type": "string",
            "description": "Human-readable display label for the activity.",
        },
        "project_group_id": {
            "type": "string",
            "description": (
                "TDEI project group UUID. Stored as metadata to document"
                " which project group this workspace belongs to. Not used"
                " for authentication — access is granted by manually adding"
                " the Mapping Momentum TDEI account to the project group."
            ),
        },
        "workspace_id": {
            "type": "integer",
            "description": "TDEI Workspace ID (integer).",
        },
        "environment": {
            "type": "string",
            "enum": list(SUPPORTED_ENVIRONMENTS),
            "description": "TDEI API environment (prod, stage, or dev). Required.",
        },
        "time_window": TIME_WINDOW_SCHEMA,
        "editors": EDITORS_SCHEMA,
        "quest_definition_url": {
            "type": "string",
            "description": (
                "Raw URL of the upstream asr-quests quest definition file."
                " Written by capture-quests; report runs read only the"
                " committed quest-definition.json cache."
            ),
        },
        "quest_definition_retrieval_date": {
            "type": "string",
            "description": (
                "UTC ISO 8601 datetime when capture-quests last refreshed"
                " the committed quest-definition.json cache."
                " Set automatically; never set manually."
            ),
        },
    },
}


# ---------------------------------------------------------------------------
# Optional top-level objects
# ---------------------------------------------------------------------------

REPORT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "title": {
            "type": "string",
            "description": "Report page title; defaults to event name.",
        },
        "subtitle": {
            "type": "string",
            "description": (
                "Report subtitle; defaults to '<date> · <activity label>'."
            ),
        },
    },
}

SHOWCASE_PHOTO_SCHEMA: dict[str, Any] = {
    "type": "object",
    "required": ["src"],
    "additionalProperties": False,
    "properties": {
        "src": {
            "type": "string",
            "description": (
                "URL or path relative to the event directory."
                " Relative paths are resolved and validated at load time."
            ),
        },
        "caption": {
            "type": "string",
            "description": "Optional caption displayed beneath the photo.",
        },
    },
}

PICTURE_SCHEMA: dict[str, Any] = {
    "oneOf": [
        {
            "type": "string",
            "minLength": 1,
            "description": "Relative path to an image file.",
        },
        {
            "type": "object",
            "required": ["src"],
            "additionalProperties": False,
            "properties": {
                "src": {
                    "type": "string",
                    "minLength": 1,
                    "description": "Relative path to an image file.",
                },
                "caption": {
                    "type": "string",
                    "description": "Optional image caption.",
                },
            },
        },
    ]
}

PICTURES_SCHEMA: dict[str, Any] = {
    "oneOf": [
        {
            "type": "string",
            "minLength": 1,
            "description": "Relative path to an image directory.",
        },
        {
            "type": "array",
            "items": PICTURE_SCHEMA,
            "description": "Relative paths to individual image files.",
        },
    ]
}

QUOTE_SCHEMA: dict[str, Any] = {
    "oneOf": [
        {
            "type": "string",
            "minLength": 1,
        },
        {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "quote": {"type": "string", "minLength": 1},
                "text": {"type": "string", "minLength": 1},
                "first_name": {"type": "string"},
                "last_name": {"type": "string"},
                "organization": {"type": "string"},
                "title": {"type": "string"},
            },
            "anyOf": [{"required": ["quote"]}, {"required": ["text"]}],
        },
    ]
}

QUOTES_SCHEMA: dict[str, Any] = {
    "type": "array",
    "items": QUOTE_SCHEMA,
}

SLIDESHOW_URL_SCHEMA: dict[str, Any] = {
    "oneOf": [
        {
            "type": "string",
            "minLength": 1,
            "description": "URL to a slideshow or image directory.",
        },
        {
            "type": "array",
            "minItems": 1,
            "items": {
                "type": "string",
                "minLength": 1,
                "description": "URL to an individual image.",
            },
            "description": "URLs to individual slideshow images.",
        },
    ]
}

VIDEO_URL_SCHEMA: dict[str, Any] = {
    "type": "string",
    "minLength": 1,
    "description": "URL to a hosted video or a video file.",
}

# Content may be placed at the event level or in ``report``.  Keeping both
# locations valid lets event metadata stay separate from presentation options.
REPORT_SCHEMA["properties"].update(
    {
        "pictures": PICTURES_SCHEMA,
        "quotes": QUOTES_SCHEMA,
        "slideshow_url": SLIDESHOW_URL_SCHEMA,
        "video_url": VIDEO_URL_SCHEMA,
    }
)

# v1: only workspace activities are allowed; the schema uses oneOf so that
# future activity types can be added here without restructuring.
ACTIVITY_SCHEMA: dict[str, Any] = {
    "oneOf": [WORKSPACE_ACTIVITY_SCHEMA],
}

EVENT_CONFIG_SCHEMA: dict[str, Any] = {
    "$schema": "http://json-schema.org/draft-07/schema#",
    "type": "object",
    "required": ["schema_version", "type", "id", "name", "date", "activities"],
    "additionalProperties": False,
    "allOf": [
        {
            "if": {
                "properties": {"schema_version": {"const": "1.1"}},
                "required": ["schema_version"],
            },
            "then": {
                "not": {"required": ["redact_note_content"]},
                "properties": {
                    "redact_note_content": False,
                },
            },
        },
        {
            "if": {
                "properties": {"schema_version": {"enum": ["1.1", "1.2"]}},
                "required": ["schema_version"],
            },
            "then": {
                "properties": {
                    "activities": {"items": {"properties": {"editors": False}}},
                },
            },
        },
    ],
    "properties": {
        "schema_version": {
            "type": "string",
            "enum": sorted(SUPPORTED_SCHEMA_VERSIONS),
        },
        "type": {
            "type": "string",
            "const": "event",
        },
        "id": {
            "type": "string",
            "description": "Slug-safe event identifier (used in output paths).",
        },
        "name": {
            "type": "string",
            "description": "Human-readable event name.",
        },
        "date": {
            "type": "string",
            "description": "Primary date of the event in YYYY-MM-DD format.",
        },
        "publish": {
            "type": "boolean",
            "description": "Include this event and its reports in publication inputs.",
        },
        "redact_note_content": {
            "type": "boolean",
            "description": (
                "Available since schema 1.2. Replace note text with a placeholder "
                "in anonymized reports. Note markers and locations remain visible."
            ),
        },
        "activities": {
            "type": "array",
            "minItems": 1,
            "items": ACTIVITY_SCHEMA,
        },
        # Optional in every supported schema version.
        "report": REPORT_SCHEMA,
        "showcase_photos": {
            "type": "array",
            "items": SHOWCASE_PHOTO_SCHEMA,
            "description": "Participant photos shown in the report hero strip.",
        },
        "pictures": PICTURES_SCHEMA,
        "quotes": QUOTES_SCHEMA,
        "slideshow_url": SLIDESHOW_URL_SCHEMA,
        "video_url": VIDEO_URL_SCHEMA,
    },
}
