"""Tests for the event-level quest-definition cache CLI behavior."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import mm.cli as cli


def _event_config(event_dir: Path, urls: tuple[str, ...]) -> dict[str, Any]:
    """Build a small config with one Workspace activity per quest URL."""
    return {
        "_event_dir": event_dir,
        "activities": [
            {
                "id": f"activity-{index}",
                "type": "workspace",
                "quest_definition_url": url,
            }
            for index, url in enumerate(urls, start=1)
        ],
    }


def test_capture_quests_writes_one_shared_event_cache(
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    """Capture one shared definition and stamp each using activity."""
    event_json = tmp_path / "event.json"
    event_json.write_text("{}", encoding="utf-8")
    config = _event_config(tmp_path, ("https://example.com/q.json",) * 2)
    captures: list[tuple[str, Path]] = []
    stamps: list[tuple[Path, str, str]] = []

    monkeypatch.setattr("mm.config.loader.load_event_config", lambda _: config)

    def capture(url: str, dest: Path) -> str:
        captures.append((url, dest))
        return "2026-06-10T22:00:00Z"

    monkeypatch.setattr("mm.quests.capture.capture_quest_definition", capture)
    monkeypatch.setattr(
        "mm.quests.capture.stamp_retrieval_date",
        lambda path, activity_id, retrieved: stamps.append(
            (path, activity_id, retrieved)
        ),
    )

    assert cli.run_cli(["capture-quests", "--config", str(event_json)]) == 0
    expected_capture = (
        "https://example.com/q.json",
        tmp_path / "quest-definition.json",
    )
    assert captures == [expected_capture]
    assert stamps == [
        (event_json, "activity-1", "2026-06-10T22:00:00Z"),
        (event_json, "activity-2", "2026-06-10T22:00:00Z"),
    ]


def test_capture_quests_rejects_multiple_unique_definitions(
    tmp_path: Path,
    monkeypatch: Any,
    capsys: Any,
) -> None:
    """Refuse to overwrite one event cache with different quest definitions."""
    event_json = tmp_path / "event.json"
    event_json.write_text("{}", encoding="utf-8")
    config = _event_config(
        tmp_path,
        ("https://example.com/one.json", "https://example.com/two.json"),
    )
    captures: list[tuple[str, Path]] = []

    monkeypatch.setattr("mm.config.loader.load_event_config", lambda _: config)
    monkeypatch.setattr(
        "mm.quests.capture.capture_quest_definition",
        lambda url, dest: captures.append((url, dest)) or "2026-06-10T22:00:00Z",
    )

    assert cli.run_cli(["capture-quests", "--config", str(event_json)]) == 1
    assert captures == []
    assert "split activities" in capsys.readouterr().err
