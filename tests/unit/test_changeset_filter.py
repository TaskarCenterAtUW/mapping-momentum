"""Tests for setup-changeset detection and editor filtering."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

import mm.cli as cli
from mm import pipeline
from mm.quests.loader import QuestDefinition
from mm.sources.changeset_filter import (
    editor_matches,
    is_editor_allowed,
    is_setup_changeset,
)


def _changeset(created_by: str | None, comment: str = "", cid: int = 1) -> Any:
    tags = {"comment": comment}
    if created_by is not None:
        tags["created_by"] = created_by
    return {"id": cid, "tags": tags}


@pytest.mark.parametrize(
    ("created_by", "comment"),
    [
        ("TDEI Workspaces", "Import workspace"),
        ("TDEI Workspaces", "Merge of workspaces 2100 and 2225"),
        (
            "Workspaces Orchestrator",
            "Changeset for workspace 3220 Import (nodes batch 1)",
        ),
        (
            "Workspaces Orchestrator",
            "Changeset for workspace 3220 Import (ways batch 12)",
        ),
    ],
)
def test_setup_changesets_are_recognized(created_by: str, comment: str) -> None:
    """Recognize each known import and merge format, including later batches."""
    assert is_setup_changeset(_changeset(created_by, comment))


@pytest.mark.parametrize(
    ("created_by", "comment"),
    [
        ("TDEI Workspaces", "Fix crossings"),
        ("TDEI Workspaces", ""),
        ("Workspaces Orchestrator", "Fix crossings"),
        ("Rapid 2.5.6", "Import workspace"),
        ("Rapid 2.3.2", "init"),
        (None, "Import workspace"),
    ],
)
def test_mapping_changesets_are_not_setup(created_by: str | None, comment: str) -> None:
    """Require both the setup name and its comment, never just one."""
    assert not is_setup_changeset(_changeset(created_by, comment))


def test_changeset_without_tags_is_not_setup() -> None:
    """Keep changesets whose metadata has no tags."""
    assert not is_setup_changeset({"id": 1})


@pytest.mark.parametrize(
    ("created_by", "name", "expected"),
    [
        ("Rapid 2.5.6", "Rapid", True),
        ("rapid 2.5.6", "RAPID", True),
        ("Rapid", "Rapid", True),
        ("JOSM/1.5 (19000 en)", "JOSM", True),
        ("AVIV ScoutRoute Android 1.4", "AVIV ScoutRoute", True),
        ("Rapid 2.5.6", "Rapid 2.5.6", True),
        ("GIG 1.2.5(1)", "AVIV ScoutRoute", True),
        ("GIG 1.0(38)", "aviv  scoutroute", True),
        ("GoInfoGame Android 1.0.17", "AVIV ScoutRoute", True),
        ("GIG 1.2.5(1)", "GIG", True),
        ("AVIV ScoutRoute Android 1.2.4", "GIG", False),
        ("GIGA 1.0", "AVIV ScoutRoute", False),
        ("Rapid 2.5.6", "AVIV ScoutRoute", False),
        ("Rapid 2.5.60", "Rapid 2.5.6", False),
        ("Rapidly 1.0", "Rapid", False),
        ("Not Rapid 1.0", "Rapid", False),
        ("", "Rapid", False),
    ],
)
def test_editor_name_matching(created_by: str, name: str, expected: bool) -> None:
    """Match whole names and ignore the version that follows."""
    assert editor_matches(created_by, name) is expected


@pytest.mark.parametrize(
    ("created_by", "is_scoutroute"),
    [
        ("AVIV ScoutRoute Android 1.2.11", True),
        ("GoInfoGame Android 1.0.17", True),
        ("GIG 1.2.11(2)", True),
        ("Rapid 2.5.6", False),
        ("JOSM/1.5 (19556 SVN en)", False),
    ],
)
def test_scoutroute_aliases_apply_to_allow_and_disallow(
    created_by: str, is_scoutroute: bool
) -> None:
    """Cover every name ScoutRoute records when a config lists only the app."""
    changeset = _changeset(created_by)
    assert is_editor_allowed(changeset, {"allow": ["AVIV ScoutRoute"]}) is is_scoutroute
    assert (
        is_editor_allowed(changeset, {"disallow": ["AVIV ScoutRoute"]})
        is not is_scoutroute
    )


def test_editor_rules_for_missing_created_by() -> None:
    """An unnamed editor fails an allow list and passes a disallow list."""
    unnamed = _changeset(None)
    assert is_editor_allowed(unnamed, None)
    assert not is_editor_allowed(unnamed, {"allow": ["Rapid"]})
    assert is_editor_allowed(unnamed, {"disallow": ["Rapid"]})


def _node(user: str, changeset: int, minute: int, **tags: str) -> str:
    children = "".join(f'<tag k="{k}" v="{v}"/>' for k, v in tags.items())
    return (
        f'<node id="7" lat="47.6" lon="-122.3" user="{user}" uid="1" '
        f'changeset="{changeset}" timestamp="2026-10-01T10:{minute:02d}:00Z">'
        f"{children}</node>"
    )


_SCOUT_EDIT = _node("scout", 3, 3, surface="asphalt", width="wide")
_RAPID_LAST = _node("rapid", 4, 4, surface="gravel", width="wide")
_DOWNLOADS = {
    2: _node("rapid", 2, 2, surface="asphalt"),
    3: _SCOUT_EDIT,
    4: _RAPID_LAST,
}


def _run(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    editors: dict[str, list[str]] | None = None,
    include_setup_changesets: bool = False,
) -> tuple[dict[str, Any], list[int], list[dict[str, Any]]]:
    """Run the pipeline on one node edited by Rapid, ScoutRoute, then Rapid."""
    (tmp_path / "quest-definition.json").write_text("{}", encoding="utf-8")
    labels = {
        "surface": {"asphalt": "Asphalt", "gravel": "Gravel"},
        "width": {"wide": "Wide"},
    }
    quest_def = QuestDefinition(
        tag_to_category={"surface": "Sidewalk", "width": "Sidewalk"},
        tag_to_title={"surface": "Surface?", "width": "Width?"},
        tag_value_to_label=labels,
    )
    downloads: list[int] = []
    log_rows: list[dict[str, Any]] = []

    def fake_download(_env: str, _workspace: int, cid: int, _token: str) -> bytes:
        downloads.append(cid)
        body = _DOWNLOADS.get(cid, "")
        return f"<osmChange><modify>{body}</modify></osmChange>".encode()

    def record_log(rows: list[dict[str, Any]], *_args: Any) -> None:
        log_rows.extend(rows)

    metadata = [
        _changeset("TDEI Workspaces", "Import workspace", 1),
        _changeset("Rapid 2.5.6", "roads", 2),
        _changeset("AVIV ScoutRoute Android 1.4", "quest", 3),
        _changeset("Rapid 2.5.6", "roads", 4),
    ]
    monkeypatch.setattr(pipeline, "load_quest_definition", lambda _p: quest_def)
    monkeypatch.setattr(pipeline, "fetch_bbox", lambda *_a: (0, 0, 1, 1))
    monkeypatch.setattr(
        pipeline, "fetch_osm_xml", lambda *_a: f"<osm>{_RAPID_LAST}</osm>".encode()
    )
    monkeypatch.setattr(pipeline, "fetch_changesets", lambda *_a: metadata)
    monkeypatch.setattr(pipeline, "fetch_changeset_xml", fake_download)
    monkeypatch.setattr(pipeline, "fetch_notes", lambda *_a: [])
    monkeypatch.setattr(pipeline, "write_quest_answer_log", record_log)
    activity: dict[str, Any] = {
        "id": "aviv-scoutroute",
        "type": "workspace",
        "environment": "prod",
        "workspace_id": 1,
        "time_window": {
            "start": "2026-10-01T10:00:00Z",
            "end": "2026-10-01T11:00:00Z",
        },
    }
    if editors:
        activity["editors"] = editors
    stats = pipeline.run_activity(
        {"_event_dir": tmp_path, "id": "sample", "name": "S", "date": "2026-10-01"},
        activity,
        output_dir=tmp_path / "out",
        access_token="token",
        include_quest_answer_log=True,
        include_setup_changesets=include_setup_changesets,
    )
    return stats, downloads, log_rows


def test_setup_changeset_is_never_downloaded_by_default(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Skip setup before download so an oversized import cannot fail a run."""
    stats, downloads, _ = _run(tmp_path, monkeypatch)
    captured = capsys.readouterr()

    assert downloads == [2, 3, 4]
    assert stats["changeset_count"] == 3
    assert "Skipped 1 workspace setup changeset(s)." in captured.err
    assert captured.out == ""


def test_setup_changeset_can_be_included(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Download setup changesets when the override is set."""
    _, downloads, _ = _run(tmp_path, monkeypatch, include_setup_changesets=True)
    assert downloads == [1, 2, 3, 4]


@pytest.mark.parametrize(
    "editors", [{"allow": ["AVIV ScoutRoute"]}, {"disallow": ["Rapid"]}]
)
def test_editor_filter_counts_only_allowed_edits(
    editors: dict[str, list[str]], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Credit ScoutRoute only with its own answer, before and after Rapid edits."""
    stats, _, log_rows = _run(tmp_path, monkeypatch, editors=editors)

    assert stats["changeset_count"] == 1
    assert [item["user"] for item in stats["contributors_breakdown"]] == ["scout"]
    assert stats["markers"][0]["tags"]["surface"] == "asphalt"
    # Rapid had already set the surface, so only the width is ScoutRoute's.
    assert [(row["submitted_by"], row["question_tag"]) for row in log_rows] == [
        ("scout", "width")
    ]


def test_editor_filter_can_leave_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Produce an empty report when no changeset matches the allow list."""
    stats, _, log_rows = _run(tmp_path, monkeypatch, editors={"allow": ["JOSM"]})
    assert stats["changeset_count"] == 0
    assert stats["markers"] == []
    assert log_rows == []


@pytest.mark.parametrize("flags", [[], ["--include-setup-changesets"]])
def test_event_command_passes_setup_flag(
    flags: list[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Forward the override from the command line to the pipeline."""
    event_path = tmp_path / "event.json"
    event_path.write_text(json.dumps({}), encoding="utf-8")
    config = {"id": "e", "activities": [{"id": "a", "environment": "prod"}]}
    seen: list[bool] = []

    def record_run(*_args: Any, **kwargs: Any) -> dict[str, Any]:
        seen.append(kwargs["include_setup_changesets"])
        return {}

    monkeypatch.setattr("mm.config.loader.load_event_config", lambda _p: config)
    monkeypatch.setattr("mm.pipeline.run_activity", record_run)
    monkeypatch.setattr(cli, "_get_access_token", lambda _env: "token")

    assert cli.run_cli(["event", "--config", str(event_path), *flags]) == 0
    assert seen == [bool(flags)]
