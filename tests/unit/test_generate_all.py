"""Tests for the versioned report output directory structure."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from mm.publication import default_anonymized_root
from utilities import generate_all


def test_generate_all_uses_sibling_versioned_output_roots(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Write full and anonymized output beneath sibling versioned roots."""
    version = "1.2.3"
    (tmp_path / "pyproject.toml").write_text(
        f'[project]\nversion = "{version}"\n',
        encoding="utf-8",
    )
    monkeypatch.setattr(generate_all, "ROOT", tmp_path)
    configs: list[generate_all.EventConfig] = [
        (
            tmp_path / "configs" / "events" / "first-event" / "event.json",
            {"id": "first-event", "activities": [{"id": "aviv-scoutroute"}]},
        ),
        (
            tmp_path / "configs" / "events" / "second-event" / "event.json",
            {"id": "second-event", "activities": [{"id": "aviv-scoutroute"}]},
        ),
    ]

    def discover_configs(config_root: Path) -> list[generate_all.EventConfig]:
        assert config_root == tmp_path / "configs" / "events"
        return configs

    monkeypatch.setattr(generate_all, "_discover_event_configs", discover_configs)

    cli_calls: list[list[str]] = []

    def record_cli_call(arguments: list[str]) -> int:
        cli_calls.append(arguments)
        return 0

    monkeypatch.setattr(generate_all, "run_cli", record_cli_call)
    anonymized_roots: list[tuple[Path, Path]] = []

    anonymized_event_ids: list[str] = []

    def record_anonymized_roots(
        config: dict[str, Any],
        full_root: Path,
        anonymized_root: Path,
    ) -> None:
        anonymized_roots.append((full_root, anonymized_root))
        anonymized_event_ids.append(config["id"])

    monkeypatch.setattr(
        generate_all,
        "_render_anonymized_event",
        record_anonymized_roots,
    )

    full_root = tmp_path / "local-output" / "v1.2.3" / "full"
    for _, config in configs:
        for activity in config["activities"]:
            stats_path = (
                full_root / "events" / config["id"] / activity["id"] / "stats.json"
            )
            stats_path.parent.mkdir(parents=True, exist_ok=True)
            stats_path.write_text("{}\n", encoding="utf-8")
    aggregate_configs: list[generate_all.AggregateConfig] = [
        {
            "id": "sample",
            "title": "SAMPLE Aggregate Contribution Report",
            "path": tmp_path / "configs" / "aggregates" / "sample.json",
            "reports": [
                {
                    "event_id": config["id"],
                    "activity_id": "aviv-scoutroute",
                    "event_config": config,
                    "activity": config["activities"][0],
                }
                for _, config in configs
            ],
        },
        {
            "id": "all",
            "title": "All Events Aggregate Contribution Report",
            "path": tmp_path / "configs" / "aggregates" / "all.json",
            "reports": [
                {
                    "event_id": config["id"],
                    "activity_id": "aviv-scoutroute",
                    "event_config": config,
                    "activity": config["activities"][0],
                }
                for _, config in configs
            ],
        },
    ]

    def discover_aggregate_configs(
        config_root: Path,
        event_configs: list[generate_all.EventConfig],
    ) -> list[generate_all.AggregateConfig]:
        assert config_root == tmp_path / "configs" / "aggregates"
        assert event_configs == configs
        return aggregate_configs

    monkeypatch.setattr(
        generate_all,
        "_discover_aggregate_configs",
        discover_aggregate_configs,
    )
    aggregate_titles: list[str] = []
    aggregate_calls: list[tuple[list[Path], str]] = []

    def aggregate_reports(
        paths: list[Path],
        *,
        title: str,
    ) -> dict[str, Any]:
        assert paths == [
            full_root / "events" / config["id"] / "aviv-scoutroute" / "stats.json"
            for _, config in configs
        ]
        aggregate_titles.append(title)
        aggregate_calls.append((paths, title))
        return {"title": title}

    def render_aggregate_report(stats: dict[str, Any]) -> str:
        assert "title" in stats
        return "<html></html>"

    monkeypatch.setattr(generate_all, "aggregate_reports", aggregate_reports)
    monkeypatch.setattr(
        generate_all,
        "render_aggregate_report",
        render_aggregate_report,
    )
    aggregate_output_roots: list[Path] = []
    aggregate_reports_written: list[tuple[dict[str, Any], str, Path, str]] = []

    def record_aggregate_output(
        stats: dict[str, Any],
        html: str,
        output_root: Path,
        series: str,
    ) -> None:
        aggregate_output_roots.append(output_root)
        aggregate_reports_written.append((stats, html, output_root, series))

    monkeypatch.setattr(
        generate_all,
        "write_aggregate_report",
        record_aggregate_output,
    )
    anonymized_aggregate_roots: list[tuple[Path, Path]] = []
    anonymized_series_ids: list[list[str]] = []

    def record_anonymized_aggregate_roots(
        series_ids: list[str],
        full_root: Path,
        anonymized_root: Path,
    ) -> None:
        anonymized_aggregate_roots.append((full_root, anonymized_root))
        anonymized_series_ids.append(series_ids)

    monkeypatch.setattr(
        generate_all,
        "_render_anonymized_aggregates",
        record_anonymized_aggregate_roots,
    )

    assert generate_all.main([]) == 0

    full_root = tmp_path / "local-output" / "v1.2.3" / "full"
    anonymized_root = tmp_path / "local-output" / "v1.2.3" / "anonymized"
    for arguments in cli_calls:
        output_index = arguments.index("--output-dir") + 1
        assert arguments[output_index] == str(full_root)
    assert anonymized_roots == [(full_root, anonymized_root)] * len(configs)
    assert anonymized_event_ids == ["first-event", "second-event"]
    assert aggregate_output_roots == [full_root] * 2
    assert aggregate_calls == [
        (
            [
                full_root / "events" / config["id"] / "aviv-scoutroute" / "stats.json"
                for _, config in configs
            ],
            "SAMPLE Aggregate Contribution Report",
        ),
        (
            [
                full_root / "events" / config["id"] / "aviv-scoutroute" / "stats.json"
                for _, config in configs
            ],
            "All Events Aggregate Contribution Report",
        ),
    ]
    assert aggregate_titles == [
        "SAMPLE Aggregate Contribution Report",
        "All Events Aggregate Contribution Report",
    ]
    assert aggregate_reports_written == [
        (
            {"title": "SAMPLE Aggregate Contribution Report"},
            "<html></html>",
            full_root,
            "sample",
        ),
        (
            {"title": "All Events Aggregate Contribution Report"},
            "<html></html>",
            full_root,
            "all",
        ),
    ]
    assert anonymized_aggregate_roots == [(full_root, anonymized_root)]
    assert anonymized_series_ids == [["sample", "all"]]


def test_anonymized_event_and_aggregate_redact_configured_note_text(
    tmp_path: Path,
) -> None:
    """Redact only anonymized outputs while retaining full aggregate content."""
    from mm.outputs.aggregate import aggregate_reports
    from mm.outputs.html_report import render_aggregate_report
    from mm.outputs.json_stats import write_stats
    from mm.outputs.quest_answer_log import write_quest_answer_log

    event_id = "2026-01-01-sample-redact"
    config: dict[str, Any] = {
        "id": event_id,
        "name": "Sample Redaction Event",
        "redact_note_content": True,
        "activities": [{"id": "aviv-scoutroute"}],
    }
    full_root = tmp_path / "full"
    anonymized_root = tmp_path / "anonymized"
    stats: dict[str, Any] = {
        "source_type": "workspace",
        "event_id": event_id,
        "event_name": config["name"],
        "activity_id": "aviv-scoutroute",
        "activity_label": "AVIV ScoutRoute",
        "window_start": "2026-01-01T10:00:00+00:00",
        "window_end": "2026-01-01T11:00:00+00:00",
        "changeset_count": 0,
        "note_count": 1,
        "contributor_count": 1,
        "contributors_breakdown": [{"user": "alice", "count": 1, "photo_count": 0}],
        "contributions_by_user": [
            {"user": "alice", "quest_answer_count": 0, "note_count": 1}
        ],
        "quest_type_breakdown": [],
        "features_created": [],
        "markers": [
            {
                "id": 19,
                "kind": "note",
                "lat": 47.6,
                "lon": -122.3,
                "user": "alice",
                "text": "Sensitive participant name",
                "versions": [],
            }
        ],
        "redact_note_content": True,
    }
    stats_path = write_stats(stats, full_root, event_id, "aviv-scoutroute")
    write_quest_answer_log([], full_root, event_id, "aviv-scoutroute")

    generate_all._render_anonymized_event(  # type: ignore[reportPrivateUsage]
        config,
        full_root,
        anonymized_root,
    )

    anonymized_stats_path = (
        anonymized_root / "events" / event_id / "aviv-scoutroute" / "stats.json"
    )
    anonymized_stats = generate_all.read_json(anonymized_stats_path)
    assert anonymized_stats["markers"][0]["text"] == "(Note content hidden.)"
    assert anonymized_stats["markers"][0]["lat"] == 47.6
    assert anonymized_stats["markers"][0]["lon"] == -122.3
    assert anonymized_stats["markers"][0]["id"] == 19
    assert "Sensitive participant name" not in (
        anonymized_root / "events" / event_id / "aviv-scoutroute" / "index.html"
    ).read_text(encoding="utf-8")
    full_stats = generate_all.read_json(stats_path)
    assert full_stats["markers"][0]["text"] == "Sensitive participant name"

    full_aggregate = aggregate_reports([stats_path])
    assert full_aggregate["markers"][0]["text"] == "Sensitive participant name"
    assert full_aggregate["events"][0]["redact_note_content"] is True
    anonymized_aggregate = generate_all.anonymize_stats(full_aggregate)
    aggregate_html = render_aggregate_report(anonymized_aggregate)
    assert anonymized_aggregate["markers"][0]["text"] == "(Note content hidden.)"
    assert "Sensitive participant name" not in aggregate_html
    assert "Note content hidden." in aggregate_html


def test_explicit_aggregate_configs_preserve_report_order(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Aggregate only the configured reports, in their configured order."""
    config_root = tmp_path / "configs" / "aggregates"
    config_root.mkdir(parents=True)
    aggregate_config: dict[str, Any] = {
        "id": "custom",
        "title": "Custom Aggregate",
        "reports": [
            {"event_id": "second-event", "activity_id": "aviv-scoutroute"},
            {"event_id": "first-event", "activity_id": "aviv-scoutroute"},
        ],
    }
    (config_root / "custom.json").write_text(
        json.dumps(aggregate_config),
        encoding="utf-8",
    )
    event_configs: list[generate_all.EventConfig] = [
        (
            tmp_path / "events" / "first-event" / "event.json",
            {"id": "first-event", "activities": [{"id": "aviv-scoutroute"}]},
        ),
        (
            tmp_path / "events" / "second-event" / "event.json",
            {"id": "second-event", "activities": [{"id": "aviv-scoutroute"}]},
        ),
        (
            tmp_path / "events" / "unlisted-event" / "event.json",
            {"id": "unlisted-event", "activities": [{"id": "aviv-scoutroute"}]},
        ),
    ]

    configs = generate_all._discover_aggregate_configs(  # type: ignore[reportPrivateUsage]
        config_root,
        event_configs,
    )
    assert [report["event_id"] for report in configs[0]["reports"]] == [
        "second-event",
        "first-event",
    ]

    full_root = tmp_path / "full"
    report_paths = [
        full_root / "events" / "second-event" / "aviv-scoutroute" / "stats.json",
        full_root / "events" / "first-event" / "aviv-scoutroute" / "stats.json",
    ]
    for path in report_paths:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{}\n", encoding="utf-8")

    calls: list[tuple[list[Path], str]] = []

    def aggregate_reports(paths: list[Path], *, title: str) -> dict[str, Any]:
        calls.append((paths, title))
        return {"events": [], "title": title}

    written_ids: list[str] = []
    monkeypatch.setattr(generate_all, "aggregate_reports", aggregate_reports)

    def render_aggregate_report(stats: dict[str, Any]) -> str:
        assert stats == {"events": [], "title": "Custom Aggregate"}
        return "<html></html>"

    def write_aggregate_report(
        stats: dict[str, Any],
        html: str,
        output_root: Path,
        report_id: str,
    ) -> None:
        assert stats == {"events": [], "title": "Custom Aggregate"}
        assert html == "<html></html>"
        assert output_root == full_root
        written_ids.append(report_id)

    monkeypatch.setattr(
        generate_all,
        "render_aggregate_report",
        render_aggregate_report,
    )
    monkeypatch.setattr(
        generate_all,
        "write_aggregate_report",
        write_aggregate_report,
    )

    assert generate_all._generate_non_anonymized_aggregates(  # type: ignore[reportPrivateUsage]
        configs,
        full_root,
    ) == ["custom"]
    assert calls == [(report_paths, "Custom Aggregate")]
    assert written_ids == ["custom"]


def test_anonymized_aggregates_use_root_level_output_paths(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Read aggregate stats and write reports from their versioned roots."""
    full_root = tmp_path / "full"
    anonymized_root = tmp_path / "anonymized"
    stats_path = full_root / "aggregates" / "custom" / "stats.json"
    stats_path.parent.mkdir(parents=True)
    stats_path.write_text(
        json.dumps({"events": [], "title": "Custom Aggregate"}),
        encoding="utf-8",
    )

    def anonymize_stats(stats: dict[str, Any]) -> dict[str, Any]:
        assert stats == {"events": [], "title": "Custom Aggregate"}
        return {**stats, "anonymized": True}

    def render_aggregate_report(stats: dict[str, Any]) -> str:
        assert stats == {
            "events": [],
            "title": "Custom Aggregate",
            "anonymized": True,
        }
        return "<html></html>"

    written: list[tuple[Path, str]] = []

    def write_aggregate_report(
        stats: dict[str, Any],
        html: str,
        output_root: Path,
        report_id: str,
    ) -> None:
        assert stats["anonymized"] is True
        assert report_id == "custom"
        written.append((output_root, html))

    monkeypatch.setattr(generate_all, "anonymize_stats", anonymize_stats)
    monkeypatch.setattr(
        generate_all,
        "render_aggregate_report",
        render_aggregate_report,
    )
    monkeypatch.setattr(
        generate_all,
        "write_aggregate_report",
        write_aggregate_report,
    )

    generate_all._render_anonymized_aggregates(  # type: ignore[reportPrivateUsage]
        ["custom"],
        full_root,
        anonymized_root,
    )

    assert written == [(anonymized_root, "<html></html>")]


def test_aggregate_config_rejects_missing_or_unpublished_events(
    tmp_path: Path,
) -> None:
    """Reject explicit report references to events outside the published set."""
    config_root = tmp_path / "aggregates"
    config_root.mkdir()
    config_path = config_root / "missing.json"
    config_path.write_text(
        json.dumps(
            {
                "id": "missing",
                "title": "Missing Event Aggregate",
                "reports": [
                    {
                        "event_id": "draft-event",
                        "activity_id": "aviv-scoutroute",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="unknown or unpublished event"):
        generate_all._discover_aggregate_configs(  # type: ignore[reportPrivateUsage]
            config_root,
            [],
        )


def test_aggregate_config_rejects_duplicate_report_references(
    tmp_path: Path,
) -> None:
    """Reject duplicate event/activity pairs within one aggregate config."""
    config_root = tmp_path / "aggregates"
    config_root.mkdir()
    config_path = config_root / "duplicate.json"
    config_path.write_text(
        json.dumps(
            {
                "id": "duplicate",
                "title": "Duplicate Aggregate",
                "reports": [
                    {"event_id": "sample", "activity_id": "aviv-scoutroute"},
                    {"event_id": "sample", "activity_id": "aviv-scoutroute"},
                ],
            }
        ),
        encoding="utf-8",
    )
    event_configs: list[generate_all.EventConfig] = [
        (
            tmp_path / "events" / "sample" / "event.json",
            {"id": "sample", "activities": [{"id": "aviv-scoutroute"}]},
        )
    ]

    with pytest.raises(ValueError, match="duplicate report"):
        generate_all._discover_aggregate_configs(  # type: ignore[reportPrivateUsage]
            config_root,
            event_configs,
        )


def test_configured_aggregate_fails_if_source_stats_are_missing(
    tmp_path: Path,
) -> None:
    """Fail rather than silently omitting a configured source report."""
    config: generate_all.AggregateConfig = {
        "id": "sample",
        "title": "Sample Aggregate",
        "path": tmp_path / "sample.json",
        "reports": [
            {
                "event_id": "sample-event",
                "activity_id": "aviv-scoutroute",
                "event_config": {
                    "id": "sample-event",
                    "activities": [{"id": "aviv-scoutroute"}],
                },
                "activity": {"id": "aviv-scoutroute"},
            }
        ],
    }

    with pytest.raises(FileNotFoundError, match="missing configured source reports"):
        generate_all._aggregate_stats_paths(  # type: ignore[reportPrivateUsage]
            config,
            tmp_path,
        )


def test_discovery_excludes_configs_marked_not_for_publication(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Draft event configs do not participate in the public generation flow."""
    monkeypatch.setattr(generate_all, "ROOT", tmp_path)
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nversion = "1.2.3"\n',
        encoding="utf-8",
    )
    public_path = tmp_path / "configs" / "events" / "public" / "event.json"
    draft_path = tmp_path / "configs" / "events" / "draft" / "event.json"
    public_path.parent.mkdir(parents=True)
    draft_path.parent.mkdir(parents=True)
    public_path.write_text("{}\n", encoding="utf-8")
    draft_path.write_text("{}\n", encoding="utf-8")

    configs: dict[Path, dict[str, Any]] = {
        public_path: {"id": "public-event"},
        draft_path: {"id": "draft-event", "publish": False},
    }

    def load_config(path: Path) -> dict[str, Any]:
        return configs[path]

    monkeypatch.setattr(generate_all, "load_event_config", load_config)
    cli_config_paths: list[str] = []

    def record_cli_call(arguments: list[str]) -> int:
        config_index = arguments.index("--config") + 1
        cli_config_paths.append(arguments[config_index])
        return 0

    monkeypatch.setattr(generate_all, "run_cli", record_cli_call)
    rendered_events: list[tuple[str, Path, Path]] = []

    def record_anonymized_event(
        config: dict[str, Any],
        full_root: Path,
        anonymized_root: Path,
    ) -> None:
        rendered_events.append((config["id"], full_root, anonymized_root))

    monkeypatch.setattr(
        generate_all,
        "_render_anonymized_event",
        record_anonymized_event,
    )

    def discover_no_aggregate_configs(
        config_root: Path,
        event_configs: list[generate_all.EventConfig],
    ) -> list[generate_all.AggregateConfig]:
        assert config_root == tmp_path / "configs" / "aggregates"
        assert [config["id"] for _, config in event_configs] == ["public-event"]
        return []

    monkeypatch.setattr(
        generate_all,
        "_discover_aggregate_configs",
        discover_no_aggregate_configs,
    )

    def skip_aggregates(
        aggregate_configs: list[generate_all.AggregateConfig],
        full_root: Path,
    ) -> list[str]:
        assert aggregate_configs == []
        assert full_root == tmp_path / "local-output" / "v1.2.3" / "full"
        return []

    monkeypatch.setattr(
        generate_all,
        "_generate_non_anonymized_aggregates",
        skip_aggregates,
    )

    assert generate_all.main([]) == 0
    assert cli_config_paths == [str(public_path)]
    assert rendered_events == [
        (
            "public-event",
            tmp_path / "local-output" / "v1.2.3" / "full",
            tmp_path / "local-output" / "v1.2.3" / "anonymized",
        )
    ]


def test_publication_default_uses_versioned_anonymized_root(
    tmp_path: Path,
) -> None:
    """Use the generator's versioned anonymized directory for publication."""
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nversion = "1.2.3"\n',
        encoding="utf-8",
    )

    assert default_anonymized_root(tmp_path) == (
        tmp_path / "local-output" / "v1.2.3" / "anonymized"
    )
