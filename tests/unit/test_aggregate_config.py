"""Tests for explicit aggregate configuration validation."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from mm.config.aggregates import load_aggregate_configs


def _write_config(path: Path, value: object) -> None:
    """Write a JSON value to an aggregate config fixture."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding="utf-8")


def test_aggregate_config_requires_matching_filename(tmp_path: Path) -> None:
    """Require each aggregate filename to match its output ID."""
    config_root = tmp_path / "aggregates"
    _write_config(
        config_root / "other.json",
        {
            "id": "expected",
            "title": "Expected Aggregate",
            "reports": [{"event_id": "event", "activity_id": "aviv-scoutroute"}],
        },
    )

    with pytest.raises(ValueError, match="filename must match aggregate id"):
        load_aggregate_configs(
            config_root,
            [
                {
                    "id": "event",
                    "activities": [{"id": "aviv-scoutroute"}],
                }
            ],
        )


def test_aggregate_config_rejects_unknown_activity(tmp_path: Path) -> None:
    """Reject report references to activities not configured for an event."""
    config_root = tmp_path / "aggregates"
    _write_config(
        config_root / "sample.json",
        {
            "id": "sample",
            "title": "Sample Aggregate",
            "reports": [{"event_id": "event", "activity_id": "map"}],
        },
    )

    with pytest.raises(ValueError, match="unknown activity"):
        load_aggregate_configs(
            config_root,
            [
                {
                    "id": "event",
                    "activities": [{"id": "aviv-scoutroute"}],
                }
            ],
        )


def test_aggregate_config_requires_non_empty_config_directory(
    tmp_path: Path,
) -> None:
    """Require at least one aggregate definition in report generation."""
    config_root = tmp_path / "aggregates"
    config_root.mkdir()

    with pytest.raises(ValueError, match="no aggregate JSON configs"):
        load_aggregate_configs(config_root, [])
