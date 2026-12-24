"""Tests for cross-event aggregation of generated report statistics."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pytest

from example.run_offline import run_offline
from mm.cli import run_cli
from mm.outputs.aggregate import aggregate_reports
from mm.outputs.anonymize import anonymize_stats
from mm.outputs.html_report import render_aggregate_report
from mm.outputs.json_stats import build_stats
from mm.sources.base import Element, SourceResult

UTC = timezone.utc
EXAMPLE_ROOT = Path(__file__).parents[2] / "example"


def _report_stats(
    event_id: str,
    event_name: str,
    *,
    start: str,
    quest_answers: int,
    notes: int,
    contributions: list[dict[str, Any]],
) -> dict[str, Any]:
    """Create a small per-event stats payload for aggregation tests."""
    answers = {f"ext:question_{number}": "yes" for number in range(quest_answers)}
    contributors: list[dict[str, Any]] = [
        {
            "user": item["user"],
            "count": item["quest_answer_count"] + item["note_count"],
            "photo_count": 0,
        }
        for item in contributions
    ]
    return {
        "source_type": "workspace",
        "event_id": event_id,
        "event_name": event_name,
        "activity_id": "aviv-scoutroute",
        "activity_label": "Walk/Roll",
        "window_start": start,
        "window_end": start.replace("T00:00:00", "T23:59:59"),
        "changeset_count": quest_answers,
        "note_count": notes,
        "contributor_count": len(contributions),
        "contributors_breakdown": contributors,
        "contributions_by_user": contributions,
        "quest_type_breakdown": [
            {"category": "Sidewalks", "count": quest_answers, "photo_count": 0}
        ],
        "questions_answered": [
            {"category": "Sidewalks", "total": quest_answers, "questions": []}
        ],
        "features_created": [{"feature_type": "node", "count": 1}],
        "markers": [
            {
                "id": 1,
                "type": "node",
                "kind": "quest",
                "category": "Sidewalks",
                "lat": 47.6,
                "lon": -122.3,
                "user": contributions[0]["user"] if contributions else "",
                "tags": answers,
                "readable": answers,
                "versions": [
                    {
                        "user": contributions[0]["user"],
                        "changeset": 100,
                        "tags": answers,
                    }
                ]
                if contributions
                else [],
            }
        ],
    }


def _write_report(directory: Path, stats: dict[str, Any]) -> Path:
    """Write stats.json in a report directory and return its path."""
    directory.mkdir(parents=True)
    stats_path = directory / "stats.json"
    stats_path.write_text(json.dumps(stats), encoding="utf-8")
    return stats_path


def _quest_element(id_: int, user: str, changeset: int) -> dict[str, Any]:
    """Build a minimal enriched quest element with one changeset version."""
    return {
        "type": "node",
        "id": id_,
        "timestamp": "2026-01-20T20:00:00Z",
        "user": user,
        "uid": id_,
        "changeset": changeset,
        "tags": {},
        "lat": 47.6,
        "lon": -122.3,
        "kind": "quest",
        "category": "Sidewalks",
        "versions": [
            {
                "action": "modify",
                "user": user,
                "timestamp": "2026-01-20T20:00:00Z",
                "changeset": changeset,
                "tags": {},
                "readable": {},
                "photos": [],
            }
        ],
        "photos": [],
        "readable": {},
        "geom": None,
    }


def test_build_stats_counts_distinct_quest_changesets_per_user() -> None:
    """Count one quest answer per changeset and attribute notes to their author."""
    elements: list[Element] = [
        _quest_element(1, "alice", 100),
        _quest_element(2, "alice", 100),
        _quest_element(3, "alice", 101),
        {
            "type": "note",
            "id": 99,
            "timestamp": "2026-01-20T21:00:00Z",
            "user": "alice",
            "uid": 10,
            "changeset": 0,
            "tags": {},
            "lat": 47.6,
            "lon": -122.3,
            "kind": "note",
            "category": "",
            "versions": [],
            "photos": [],
            "readable": {},
            "geom": None,
            "text": "A note",
        },
    ]
    elements[0]["changeset"] = 900
    elements[1]["changeset"] = 901
    elements[2]["changeset"] = 902
    result = SourceResult(
        source_type="workspace",
        activity_id="aviv-scoutroute",
        window_start=datetime(2026, 1, 20, tzinfo=UTC),
        window_end=datetime(2026, 1, 21, tzinfo=UTC),
        elements=elements,
    )

    stats = build_stats(result)

    assert stats["contributions_by_user"] == [
        {"user": "alice", "quest_answer_count": 2, "note_count": 1}
    ]
    assert stats["changeset_count"] == 2


def test_aggregate_reports_merges_contributor_and_sums_quest_answers(
    tmp_path: Path,
) -> None:
    """Merge a contributor's answers across reports without double-counting them."""
    first = _report_stats(
        "event-one",
        "Event One",
        start="2026-01-20T00:00:00+00:00",
        quest_answers=2,
        notes=1,
        contributions=[{"user": "alice", "quest_answer_count": 2, "note_count": 1}],
    )
    second = _report_stats(
        "event-two",
        "Event Two",
        start="2026-02-20T00:00:00+00:00",
        quest_answers=3,
        notes=2,
        contributions=[{"user": "alice", "quest_answer_count": 3, "note_count": 2}],
    )
    first_path = _write_report(
        tmp_path / "events" / "event-one" / "aviv-scoutroute",
        first,
    )
    second_path = _write_report(
        tmp_path / "events" / "event-two" / "aviv-scoutroute",
        second,
    )

    aggregate = aggregate_reports(
        [first_path.parent, second_path],
        title="Two Events",
    )

    assert aggregate["contributor_count"] == 1
    assert aggregate["questions_answered_count"] == 5
    assert aggregate["unattributed_answer_count"] == 0
    assert aggregate["note_count"] == 3
    assert aggregate["unattributed_note_count"] == 0
    assert aggregate["event_count"] == 2
    assert aggregate["contributions_by_user"] == [
        {
            "user": "alice",
            "questions_answered_count": 5,
            "changeset_count": 5,
            "note_count": 3,
            "contribution_count": 8,
        }
    ]
    assert aggregate["quest_type_breakdown"] == [
        {"category": "Sidewalks", "count": 5, "photo_count": 0}
    ]
    assert aggregate["new_feature_count"] == 2
    assert [event["event_name"] for event in aggregate["events"]] == [
        "Event One",
        "Event Two",
    ]
    assert aggregate["markers"][0]["event_name"] == "Event One"


def test_aggregate_reports_counts_questions_not_changesets(tmp_path: Path) -> None:
    """Show questions answered, credited to whoever set each current answer."""
    stats = _report_stats(
        "event-one",
        "Event One",
        start="2026-01-20T00:00:00+00:00",
        quest_answers=2,
        notes=0,
        contributions=[
            {"user": "alice", "quest_answer_count": 1, "note_count": 0},
            {"user": "bob", "quest_answer_count": 1, "note_count": 0},
        ],
    )
    first = {"ext:surface": "asphalt", "ext:width": "narrow"}
    current = {**first, "ext:width": "wide", "ext:lit": "yes"}
    stats["markers"][0].update(
        tags=current,
        readable=current,
        versions=[
            {"user": "alice", "changeset": 100, "tags": first},
            {"user": "bob", "changeset": 101, "tags": current},
        ],
    )
    stats["questions_answered"] = [
        {"category": "Sidewalks", "total": 4, "questions": []}
    ]

    aggregate = aggregate_reports([_write_report(tmp_path / "event", stats)])
    html = " ".join(render_aggregate_report(aggregate).split())

    assert aggregate["questions_answered_count"] == 4
    assert aggregate["changeset_count"] == 2
    assert aggregate["unattributed_answer_count"] == 1
    assert {
        row["user"]: row["questions_answered_count"]
        for row in aggregate["contributions_by_user"]
    } == {"alice": 1, "bob": 2}
    assert '<span class="metric-label">Questions answered</span>' in html
    assert "4 questions answered (1 unattributed)" in html
    assert "quest answers" not in html.lower()


def test_aggregate_report_note_popup_shows_escaped_text(tmp_path: Path) -> None:
    """Show note text and date in combined map popups, escaped for HTML."""
    stats = _report_stats(
        "event-one",
        "Event One",
        start="2026-01-20T00:00:00+00:00",
        quest_answers=1,
        notes=0,
        contributions=[{"user": "alice", "quest_answer_count": 1, "note_count": 0}],
    )
    html = render_aggregate_report(
        aggregate_reports([_write_report(tmp_path / "event", stats)])
    )

    assert "marker.kind === 'note' ? notePopupHtml(marker)" in html
    assert "escapeHtml(text)" in html
    assert "escapeHtml(added)" in html


def test_aggregate_report_contributor_table_fits_phones(tmp_path: Path) -> None:
    """Never force the contributor table wider than a phone screen."""
    stats = _report_stats(
        "event-one",
        "Event One",
        start="2026-01-20T00:00:00+00:00",
        quest_answers=1,
        notes=0,
        contributions=[{"user": "alice", "quest_answer_count": 1, "note_count": 0}],
    )
    html = render_aggregate_report(
        aggregate_reports([_write_report(tmp_path / "event", stats)])
    )
    rules = re.findall(r"\.contributor-table\s*\{([^}]*)\}", html)

    assert rules
    assert not any("min-width" in rule for rule in rules)


def test_aggregate_reports_labels_blank_category_uncategorized(tmp_path: Path) -> None:
    """Label a source category left blank the same way as the map legend."""
    stats = _report_stats(
        "event-one",
        "Event One",
        start="2026-01-20T00:00:00+00:00",
        quest_answers=1,
        notes=0,
        contributions=[{"user": "alice", "quest_answer_count": 1, "note_count": 0}],
    )
    stats["quest_type_breakdown"] = [{"category": "", "count": 1, "photo_count": 0}]
    path = _write_report(tmp_path / "event", stats)

    aggregate = aggregate_reports([path])

    assert aggregate["quest_type_breakdown"] == [
        {"category": "Uncategorized", "count": 1, "photo_count": 0}
    ]


def test_aggregate_preserves_note_redaction_policy_without_changing_full_text(
    tmp_path: Path,
) -> None:
    """Carry event redaction policy to anonymized markers, retaining full stats."""
    stats = _report_stats(
        "redact-event",
        "Redact Event",
        start="2026-01-20T00:00:00+00:00",
        quest_answers=1,
        notes=1,
        contributions=[{"user": "alice", "quest_answer_count": 1, "note_count": 1}],
    )
    note_marker: dict[str, Any] = {
        "id": 50,
        "kind": "note",
        "lat": 47.6,
        "lon": -122.3,
        "user": "alice",
        "text": "Sensitive participant name",
        "versions": [],
    }
    stats["markers"].append(note_marker)
    stats["redact_note_content"] = True
    stats_path = _write_report(tmp_path / "redact-event", stats)

    full_aggregate = aggregate_reports([stats_path])
    anonymized_aggregate = anonymize_stats(full_aggregate)
    anonymized_note = next(
        marker for marker in anonymized_aggregate["markers"] if marker["kind"] == "note"
    )

    assert (
        next(
            marker for marker in full_aggregate["markers"] if marker["kind"] == "note"
        )["text"]
        == "Sensitive participant name"
    )
    assert anonymized_note["text"] == "(Note content hidden.)"
    assert anonymized_note["lat"] == 47.6
    assert anonymized_note["lon"] == -122.3
    assert anonymized_note["id"] == 50
    assert full_aggregate["events"][0]["redact_note_content"] is True


def test_aggregate_reports_accepts_generated_offline_reports(tmp_path: Path) -> None:
    """Aggregate stats emitted by the complete offline event-report pipeline."""
    minimal_stats_path, _ = run_offline(
        EXAMPLE_ROOT / "minimal",
        tmp_path / "minimal-output",
    )
    maximal_stats_path, _ = run_offline(
        EXAMPLE_ROOT / "maximal",
        tmp_path / "maximal-output",
    )
    source_stats = [
        json.loads(path.read_text(encoding="utf-8"))
        for path in (minimal_stats_path, maximal_stats_path)
    ]

    aggregate = aggregate_reports([minimal_stats_path, maximal_stats_path])

    assert aggregate["event_count"] == 2
    assert aggregate["report_count"] == 2
    assert aggregate["questions_answered_count"] == sum(
        category["total"]
        for stats in source_stats
        for category in stats["questions_answered"]
    )
    assert aggregate["changeset_count"] == sum(
        stats["changeset_count"] for stats in source_stats
    )
    assert {event["event_name"] for event in aggregate["events"]} == {
        stats["event_name"] for stats in source_stats
    }


def test_aggregate_reports_derives_contributors_from_legacy_markers(
    tmp_path: Path,
) -> None:
    """Recover per-user answers, changesets, and notes from older marker histories."""
    stats = _report_stats(
        "legacy-event",
        "Legacy Event",
        start="2026-01-20T00:00:00+00:00",
        quest_answers=2,
        notes=1,
        contributions=[],
    )
    stats.pop("contributions_by_user")
    stats["contributor_count"] = 2
    stats["contributors_breakdown"] = [
        {"user": "alice", "count": 2, "photo_count": 0},
        {"user": "bob", "count": 1, "photo_count": 0},
    ]
    stats["markers"] = [
        {
            "kind": "quest",
            "user": "alice",
            "versions": [{"user": "alice", "changeset": 100}],
        },
        {
            "kind": "quest",
            "user": "alice",
            "versions": [{"user": "alice", "changeset": 100}],
        },
        {
            "kind": "quest",
            "user": "alice",
            "tags": {"ext:surface": "asphalt"},
            "readable": {"ext:surface": "Asphalt"},
            "versions": [
                {
                    "user": "alice",
                    "changeset": 101,
                    "tags": {"ext:surface": "asphalt"},
                }
            ],
        },
        {"kind": "note", "user": "bob", "versions": []},
    ]
    stats.pop("questions_answered")
    stats_path = _write_report(tmp_path / "legacy", stats)

    aggregate = aggregate_reports([stats_path])

    assert aggregate["contributor_count"] == 2
    assert aggregate["unattributed_note_count"] == 0
    assert aggregate["contributions_by_user"] == [
        {
            "user": "alice",
            "questions_answered_count": 1,
            "changeset_count": 2,
            "note_count": 0,
            "contribution_count": 1,
        },
        {
            "user": "bob",
            "questions_answered_count": 0,
            "changeset_count": 0,
            "note_count": 1,
            "contribution_count": 1,
        },
    ]


def test_aggregate_reports_uses_legacy_histories_when_stored_total_is_lower(
    tmp_path: Path,
) -> None:
    """Use complete legacy histories when their stored changeset total is stale."""
    stats = _report_stats(
        "legacy-event",
        "Legacy Event",
        start="2026-01-20T00:00:00+00:00",
        quest_answers=0,
        notes=0,
        contributions=[],
    )
    stats.pop("contributions_by_user")
    stats["contributor_count"] = 1
    stats["contributors_breakdown"] = [{"user": "alice", "count": 1, "photo_count": 0}]
    stats["markers"] = [
        {
            "kind": "quest",
            "user": "alice",
            "versions": [{"user": "alice", "changeset": 100}],
        },
    ]
    stats_path = _write_report(tmp_path / "legacy", stats)

    aggregate = aggregate_reports([stats_path])

    assert aggregate["changeset_count"] == 1
    assert aggregate["reported_changeset_count"] == 0
    assert aggregate["legacy_changeset_mismatch_event_count"] == 1
    assert aggregate["events"][0]["changeset_count"] == 1
    assert aggregate["events"][0]["reported_changeset_count"] == 0


def test_aggregate_reports_preserves_notes_without_legacy_authors(
    tmp_path: Path,
) -> None:
    """Keep global note totals when old markers do not identify their authors."""
    stats = _report_stats(
        "legacy-event",
        "Legacy Event",
        start="2026-01-20T00:00:00+00:00",
        quest_answers=1,
        notes=2,
        contributions=[],
    )
    stats.pop("contributions_by_user")
    stats["contributor_count"] = 1
    stats["contributors_breakdown"] = [{"user": "alice", "count": 1, "photo_count": 0}]
    stats["markers"] = [
        {
            "kind": "quest",
            "user": "alice",
            "versions": [{"user": "alice", "changeset": 100}],
        },
        {"kind": "note", "user": "", "versions": []},
        {"kind": "note", "user": "", "versions": []},
    ]
    stats_path = _write_report(tmp_path / "legacy", stats)

    aggregate = aggregate_reports([stats_path])
    html = render_aggregate_report(aggregate)

    assert aggregate["note_count"] == 2
    assert aggregate["unattributed_note_count"] == 2
    assert aggregate["events"][0]["unattributed_note_count"] == 2
    assert aggregate["contributions_by_user"][0]["note_count"] == 0
    assert "2 notes are included in the total" in html
    assert "could not be attributed to individual contributors" in " ".join(
        html.split()
    )


def test_aggregate_report_places_map_before_contributors_and_syncs_theme(
    tmp_path: Path,
) -> None:
    """Render the map first, expand its legend, and sync its basemap theme."""
    stats = _report_stats(
        "layout-event",
        "Layout Event",
        start="2026-01-20T00:00:00+00:00",
        quest_answers=1,
        notes=0,
        contributions=[{"user": "alice", "quest_answer_count": 1, "note_count": 0}],
    )
    stats_path = _write_report(tmp_path / "layout", stats)
    html = render_aggregate_report(aggregate_reports([stats_path]))

    assert "MM_JINJA_EMBED_" not in html
    assert re.search(
        r'<span class="bar-fill" style="width: 100(?:\.0+)?%;"></span>',
        html,
    )
    assert re.search(
        r"\.bar-fill\s*\{[^}]*border-radius:\s*inherit;",
        html,
    )
    assert re.search(
        r"\.bar-track\s*\{[^}]*overflow:\s*visible;",
        html,
    )
    assert html.index('aria-labelledby="map-heading"') < html.index(
        'aria-labelledby="contributors-heading"'
    )
    assert '<details class="map-legend" open>' in html
    assert "<summary>Map Legend</summary>" in html
    assert "Source reports must be non-anonymized" not in html
    assert ".map-wrapper .maplibregl-ctrl-group" in html
    assert ".maplibregl-popup-close-button {" in html
    assert "right: 1.25rem;" in html
    assert "background: var(--mm-surface-strong);" in html
    assert "filter: invert(1);" in html
    assert re.search(
        r"""theme\s*===\s*["']dark["']\s*\?\s*["']fiord["']\s*:\s*["']positron["']""",
        html,
    )
    assert "syncMapStyle(document.documentElement.dataset.theme);" in html
    assert "syncMapStyle(nextTheme);" in html
    assert html.index("syncMapStyle(document.documentElement.dataset.theme);") < (
        html.index("const map = new maplibregl.Map")
    )


def test_aggregate_report_reports_breadcrumb_links_to_library(
    tmp_path: Path,
) -> None:
    """Link the Reports breadcrumb to the report library."""
    stats = _report_stats(
        "breadcrumb-event",
        "Breadcrumb Event",
        start="2026-01-20T00:00:00+00:00",
        quest_answers=1,
        notes=0,
        contributions=[{"user": "alice", "quest_answer_count": 1, "note_count": 0}],
    )
    stats_path = _write_report(tmp_path / "breadcrumb", stats)
    html = render_aggregate_report(aggregate_reports([stats_path]))

    assert (
        '<li><a href="https://taskarcenteratuw.github.io/mapping-momentum/">'
        "Reports</a></li>"
    ) in html


def test_aggregate_report_metric_card_accent_spans_full_height(
    tmp_path: Path,
) -> None:
    stats = _report_stats(
        "layout-event",
        "Layout Event",
        start="2026-01-20T00:00:00+00:00",
        quest_answers=1,
        notes=0,
        contributions=[{"user": "alice", "quest_answer_count": 1, "note_count": 0}],
    )
    stats_path = _write_report(tmp_path / "layout", stats)
    html = render_aggregate_report(aggregate_reports([stats_path]))
    accent_rule = re.search(r"\.metric-card::before\s*\{([^}]*)\}", html)

    assert accent_rule is not None
    assert re.search(r"\binset:\s*0\s+auto\s+0\s+0;", accent_rule.group(1))


def test_aggregate_report_has_expected_map_attribution(
    tmp_path: Path,
) -> None:
    """Render the requested data and map provider attribution."""
    stats = _report_stats(
        "attribution-event",
        "Attribution Event",
        start="2026-01-20T00:00:00+00:00",
        quest_answers=1,
        notes=0,
        contributions=[{"user": "alice", "quest_answer_count": 1, "note_count": 0}],
    )
    stats_path = _write_report(tmp_path / "attribution", stats)
    html = " ".join(render_aggregate_report(aggregate_reports([stats_path])).split())
    expected_attribution = (
        'Data: <a href="https://workspaces.sidewalks.washington.edu/" '
        'target="_blank" rel="noopener noreferrer">TDEI Workspaces</a> '
        'contributors | Map: <a href="https://openfreemap.org" '
        'target="_blank" rel="noopener noreferrer">OpenFreeMap</a> • '
        '<a href="https://www.openmaptiles.org/" target="_blank" '
        'rel="noopener noreferrer">© OpenMapTiles</a> • '
        '<a href="https://www.openstreetmap.org/copyright" '
        'target="_blank" rel="noopener noreferrer">'
        "© OpenStreetMap contributors</a>"
    )

    assert expected_attribution in html
    assert "© Workspace contributors" not in html
    assert "new maplibregl.AttributionControl(" not in html


def test_aggregate_report_has_accessible_export_button(
    tmp_path: Path,
) -> None:
    """Expose an aggregate export button with a decorative download icon."""
    stats = _report_stats(
        "layout-event",
        "Layout Event",
        start="2026-01-20T00:00:00+00:00",
        quest_answers=1,
        notes=0,
        contributions=[{"user": "alice", "quest_answer_count": 1, "note_count": 0}],
    )
    stats_path = _write_report(tmp_path / "layout", stats)
    html = render_aggregate_report(aggregate_reports([stats_path]))

    assert re.search(
        r'<button type="button"\s+class="report-export-button"',
        html,
    )
    assert "data-export-report" in html
    assert "data-export-filename=" in html
    assert 'aria-label="Export the complete report"' in html
    assert (
        '<svg class="report-export-icon" aria-hidden="true" focusable="false"' in html
    )
    assert "<span>Export</span>" in html
    assert html.index('class="report-export-icon"') < html.index("<span>Export</span>")
    assert "URL.createObjectURL(blob)" in html


def test_aggregate_report_markers_use_maplibre_layers_and_open_popups(
    tmp_path: Path,
) -> None:
    """Keep aggregate markers attached to map rendering and hit testing."""
    stats = _report_stats(
        "map-event",
        "Map Event",
        start="2026-01-20T00:00:00+00:00",
        quest_answers=1,
        notes=0,
        contributions=[{"user": "alice", "quest_answer_count": 1, "note_count": 0}],
    )
    stats_path = _write_report(tmp_path / "map-event", stats)
    html = render_aggregate_report(aggregate_reports([stats_path]))

    assert "new maplibregl.Marker(" not in html
    assert "type: 'FeatureCollection'" in html
    assert "type: 'geojson'" in html
    assert "map.addSource(markerSourceId, {" in html
    assert "data: markerFeatures" in html
    assert "source: markerSourceId" in html
    assert "map.addLayer({" in html
    assert "coordinates: [marker.lon, marker.lat]" in html
    assert "type: 'circle'" in html
    assert "type: 'symbol'" in html
    assert (
        "renderPriority: window.MappingMomentumReport."
        "markerRenderPriority(category, kind)" in html
    )
    assert "markerLayerFilter(group, true)" in html
    assert "markerLayerFilter(group, false)" in html
    assert "markerInteractionLayerIds.push(noteMarkerLayerId)" in html
    assert "features.sort(function (left, right)" in html
    assert "'circle-radius': zoomExpressions.highlightRadius" in html
    assert "'circle-stroke-opacity': ['case', markerIsHighlighted(), 1, 0]" in html
    assert "zoomExpressions.circleRadius" in html
    assert "zoomExpressions.iconSize" in html
    assert "'icon-halo-width': zoomExpressions.iconHaloWidth" in html
    normalized_html = " ".join(html.split())
    assert (
        'iconHaloWidth: [ "interpolate", ["linear"], ["zoom"], 3, 0, 7, 0.5, '
        "11, 1.6, 15, 2, ],"
    ) in normalized_html
    assert re.findall(r'\{ id: "([^"]+)", priority: (\d+) \}', html) == [
        ("other", "1"),
        ("adjacent", "2"),
        ("other-core", "3"),
        ("sidewalks", "4"),
        ("curbs", "5"),
        ("crossings", "6"),
    ]
    assert "map.on('style.load', function () {" in html
    assert "addMarkerLayers();" in html
    circle_stroke_color = re.search(r"'circle-stroke-color':\s*(\[[^\]]+\])", html)
    icon_halo_color = re.search(r"'icon-halo-color':\s*(\[[^\]]+\])", html)
    assert circle_stroke_color is not None
    assert icon_halo_color is not None
    assert re.sub(r"\s+", "", circle_stroke_color.group(1)) == re.sub(
        r"\s+", "", icon_halo_color.group(1)
    )
    assert "map.queryRenderedFeatures(point, { layers: layers })" in html
    assert "map.on('click', function (event) {" in html
    assert "const marker = markers[Number(feature.properties.markerIndex)];" in html
    assert "if (marker) openPopup(marker);" in html


def test_aggregate_report_has_no_map_resize_control_or_interaction(
    tmp_path: Path,
) -> None:
    stats = _report_stats(
        "resize-event",
        "Resize Event",
        start="2026-01-20T00:00:00+00:00",
        quest_answers=1,
        notes=0,
        contributions=[{"user": "alice", "quest_answer_count": 1, "note_count": 0}],
    )
    stats_path = _write_report(tmp_path / "resize", stats)
    html = render_aggregate_report(aggregate_reports([stats_path]))
    assert "map-resize-handle" not in html
    assert "enableMapResize" not in html
    assert "--mm-map-height" not in html


def test_aggregate_report_contributor_rows_focus_matching_markers(
    tmp_path: Path,
) -> None:
    stats = _report_stats(
        "contributor-map-event",
        "Contributor Map Event",
        start="2026-01-20T00:00:00+00:00",
        quest_answers=1,
        notes=0,
        contributions=[{"user": "alice", "quest_answer_count": 1, "note_count": 0}],
    )
    stats_path = _write_report(tmp_path / "contributor-map", stats)
    html = render_aggregate_report(aggregate_reports([stats_path]))

    assert "data-contributor-table" in html
    assert 'data-contributor-user="alice"' in html
    assert 'aria-label="Show map contributions by alice"' in html
    assert "contributorTable.addEventListener('click'" in html
    assert "function markerHasContributor(marker, user)" in html
    assert "marker.versions.some(function (version)" in html
    assert "contributorSelected" in html
    assert "--mm-contributor-highlight" in html
    assert "map.fitBounds(bounds, { padding: 48, maxZoom: 14 });" in html


def test_aggregate_report_marker_controls_are_keyboard_accessible(
    tmp_path: Path,
) -> None:
    """Keep aggregate locations available as labelled keyboard controls."""
    stats = _report_stats(
        "map-event",
        "Map Event",
        start="2026-01-20T00:00:00+00:00",
        quest_answers=1,
        notes=0,
        contributions=[{"user": "alice", "quest_answer_count": 1, "note_count": 0}],
    )
    stats_path = _write_report(tmp_path / "map-event", stats)
    html = render_aggregate_report(aggregate_reports([stats_path]))

    assert 'id="map-marker-controls" class="sr-only" role="group"' in html
    assert "const control = document.createElement('button');" in html
    assert "'aria-label'," in html
    assert "control.addEventListener('focus', function () {" in html
    assert "map.easeTo({ center: [marker.lon, marker.lat], duration: 250 });" in html
    assert "control.addEventListener('click', function () {" in html
    assert "openPopup(marker);" in html


def test_aggregate_report_map_legend_is_keyboard_scrollable(
    tmp_path: Path,
) -> None:
    """Make the potentially scrollable map legend keyboard-focusable."""
    stats = _report_stats(
        "legend-event",
        "Legend Event",
        start="2026-01-20T00:00:00+00:00",
        quest_answers=1,
        notes=0,
        contributions=[{"user": "alice", "quest_answer_count": 1, "note_count": 0}],
    )
    stats_path = _write_report(tmp_path / "legend-event", stats)
    html = render_aggregate_report(aggregate_reports([stats_path]))

    assert (
        '<ul class="map-legend-items" id="map-legend-items" '
        'aria-label="Map symbols" tabindex="0"></ul>'
    ) in html
    assert ".map-legend-items:focus-visible" in html
    assert 'markerRenderPriority(right[0], "quest")' in html
    assert 'markerRenderPriority(left[0], "quest")' in html
    assert "return left[1].localeCompare(right[1]);" in html
    assert html.index("Array.from(categories.entries())") < html.index(
        'if (hasNotes) appendItem("Notes"'
    )


@pytest.mark.parametrize(
    ("anonymized", "user"),
    [(True, "alice"), (False, "Participant 1")],
)
def test_aggregate_reports_rejects_anonymized_sources(
    tmp_path: Path,
    anonymized: bool,
    user: str,
) -> None:
    """Refuse explicit or legacy-anonymized stats that cannot deduplicate users."""
    stats = _report_stats(
        "event-one",
        "Event One",
        start="2026-01-20T00:00:00+00:00",
        quest_answers=1,
        notes=0,
        contributions=[{"user": user, "quest_answer_count": 1, "note_count": 0}],
    )
    if anonymized:
        stats["anonymized"] = True
    stats_path = _write_report(tmp_path / str(anonymized), stats)

    with pytest.raises(ValueError, match="anonymized"):
        aggregate_reports([stats_path])


def test_aggregate_cli_writes_anonymized_summary_without_changing_sources(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Create a complete HTML report and anonymize only after contributor merging."""
    first_path = _write_report(
        tmp_path / "event-one",
        _report_stats(
            "event-one",
            "Event One",
            start="2026-01-20T00:00:00+00:00",
            quest_answers=2,
            notes=0,
            contributions=[{"user": "alice", "quest_answer_count": 2, "note_count": 0}],
        ),
    )
    second_path = _write_report(
        tmp_path / "event-two",
        _report_stats(
            "event-two",
            "Event Two",
            start="2026-02-20T00:00:00+00:00",
            quest_answers=3,
            notes=0,
            contributions=[{"user": "alice", "quest_answer_count": 3, "note_count": 0}],
        ),
    )
    output_root = tmp_path / "output"

    result = run_cli(
        [
            "aggregate",
            "--reports",
            str(first_path),
            str(second_path),
            "--report-id",
            "two-event-summary",
            "--title",
            "Two Event Contribution Summary",
            "--output-dir",
            str(output_root),
            "--anonymize",
        ]
    )

    output = output_root / "aggregates" / "two-event-summary"
    report_stats = json.loads((output / "stats.json").read_text(encoding="utf-8"))
    html = (output / "index.html").read_text(encoding="utf-8")
    capsys.readouterr()

    assert result == 0
    assert report_stats["contributor_count"] == 1
    assert report_stats["contributions_by_user"][0]["questions_answered_count"] == 5
    assert report_stats["anonymized"] is True
    assert "Two Event Contribution Summary" in html
    assert "Contributions by event" in html
    assert "Contribution mix by element type" in html
    assert "Where it happened" in html
    assert "alice" not in html
    assert "Participant 1" in html
    source_stats = json.loads(first_path.read_text(encoding="utf-8"))
    assert source_stats["contributions_by_user"][0]["user"] == "alice"


def test_aggregate_reports_rejects_duplicate_source_report(
    tmp_path: Path,
) -> None:
    """Reject duplicate source reports instead of silently doubling totals."""
    stats = _report_stats(
        "event-one",
        "Event One",
        start="2026-01-20T00:00:00+00:00",
        quest_answers=1,
        notes=0,
        contributions=[{"user": "alice", "quest_answer_count": 1, "note_count": 0}],
    )
    first_path = _write_report(tmp_path / "first", stats)
    second_path = _write_report(tmp_path / "second", stats)

    with pytest.raises(ValueError, match="duplicate report"):
        aggregate_reports([first_path, second_path])


def test_aggregate_reports_rejects_inconsistent_contributor_totals(
    tmp_path: Path,
) -> None:
    """Do not publish totals that cannot be reconciled with contributor histories."""
    stats = _report_stats(
        "event-one",
        "Event One",
        start="2026-01-20T00:00:00+00:00",
        quest_answers=2,
        notes=0,
        contributions=[{"user": "alice", "quest_answer_count": 1, "note_count": 0}],
    )
    stats_path = _write_report(tmp_path / "inconsistent", stats)

    with pytest.raises(ValueError, match="do not match changeset_count"):
        aggregate_reports([stats_path])
