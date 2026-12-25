"""Classify changesets by their metadata tags.

Two independent rules decide which changesets count as mapping activity:

- Setup changesets, which fill a workspace with existing data, are recognized
  by their exact ``created_by`` name together with their comment. The name
  alone is not enough: "TDEI Workspaces" is the Workspaces site's default for
  every changeset it creates.
- An activity's optional ``editors`` setting allows or disallows editors by
  name, ignoring the version that usually follows it.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from typing import Any

from mm.sources.base import Element, Version

# (created_by, comment pattern) pairs; both must match in full. Orchestrator
# imports are split into numbered batches, so the text after "Import" varies.
_SETUP_FORMATS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("tdei workspaces", re.compile(r"import workspace", re.IGNORECASE)),
    (
        "tdei workspaces",
        re.compile(r"merge of workspaces \d+ and \d+", re.IGNORECASE),
    ),
    (
        "workspaces orchestrator",
        re.compile(r"changeset for workspace \d+ import\b.*", re.IGNORECASE),
    ),
)

# Other names an editor writes to ``created_by``, keyed by normalized name, so
# configs only need the name people know.
_EDITOR_ALIASES: dict[str, tuple[str, ...]] = {
    "aviv scoutroute": (
        "GoInfoGame",  # The app's former name, still used by older Android builds.
        "GIG",  # Short for GoInfoGame; written by the iOS app in every version.
    ),
}


def _normalize(value: str) -> str:
    """Collapse whitespace and case for name comparison."""
    return " ".join(value.split()).casefold()


def _tags(changeset: Mapping[str, Any]) -> Mapping[str, str]:
    """Return a changeset's tags, or an empty mapping when it has none."""
    return changeset.get("tags") or {}


def is_setup_changeset(changeset: Mapping[str, Any]) -> bool:
    """Return whether *changeset* imported or merged data into a workspace."""
    tags = _tags(changeset)
    created_by = _normalize(tags.get("created_by", ""))
    comment = tags.get("comment", "").strip()
    return any(
        created_by == name and pattern.fullmatch(comment)
        for name, pattern in _SETUP_FORMATS
    )


def editor_matches(created_by: str, name: str) -> bool:
    """Return whether *created_by* starts with the whole editor *name*.

    "Rapid" matches "Rapid 2.5.6" and "JOSM" matches "JOSM/1.5 (19000)", but
    "Rapid" does not match "Rapidly 1.0". An editor's aliases match too, so
    "AVIV ScoutRoute" matches "GIG 1.2.5(1)".
    """
    value = _normalize(created_by)
    names = (name, *_EDITOR_ALIASES.get(_normalize(name), ()))
    return any(
        value.startswith(prefix) and not value[len(prefix) :][:1].isalnum()
        for prefix in map(_normalize, names)
    )


def is_editor_allowed(
    changeset: Mapping[str, Any],
    editors: Mapping[str, list[str]] | None,
) -> bool:
    """Apply an activity's ``editors`` setting to one changeset.

    A changeset without ``created_by`` never matches a name, so an ``allow``
    list leaves it out and a ``disallow`` list keeps it.
    """
    if not editors:
        return True
    created_by = _tags(changeset).get("created_by", "")
    if "allow" in editors:
        return any(editor_matches(created_by, name) for name in editors["allow"])
    return not any(editor_matches(created_by, name) for name in editors["disallow"])


def drop_changesets(
    histories: Mapping[tuple[str, int], list[Version]],
    changeset_ids: set[int],
) -> dict[tuple[str, int], list[Version]]:
    """Remove versions made in *changeset_ids*, and elements left with none.

    Filtering finished histories, rather than their input, keeps each remaining
    version's diff relative to the edit that really came before it.
    """
    kept = {
        key: [item for item in versions if item["changeset"] not in changeset_ids]
        for key, versions in histories.items()
    }
    return {key: versions for key, versions in kept.items() if versions}


def restore_last_kept_state(
    snapshot: Iterable[Element],
    histories: Mapping[tuple[str, int], list[Version]],
) -> list[Element]:
    """Show edited elements as their last kept version left them.

    The map snapshot carries the newest edit from any editor. Without this,
    a filtered-out editor's answers and username would still be counted.
    Geometry stays current because versions do not store it.
    """
    restored: list[Element] = []
    for element in snapshot:
        versions = histories.get((element["type"], element["id"]))
        if versions and element.get("changeset") != versions[-1]["changeset"]:
            last = versions[-1]
            element = {
                **element,
                "user": last["user"],
                "timestamp": last["timestamp"],
                "changeset": last["changeset"],
                "tags": last["tags"],
            }
        restored.append(element)
    return restored
