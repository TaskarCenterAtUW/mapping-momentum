"""End-to-end orchestration for one Mapping Momentum workspace activity."""

from __future__ import annotations

import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from mm.outputs.anonymize import anonymize_stats
from mm.outputs.html_report import render_report, write_report
from mm.outputs.json_stats import build_stats, write_stats
from mm.outputs.quest_answer_log import (
    build_quest_answer_log_rows,
    write_quest_answer_log,
)
from mm.quests.loader import load_quest_definition
from mm.sources.base import Element, SourceResult
from mm.sources.changeset_filter import (
    drop_changesets,
    is_editor_allowed,
    is_setup_changeset,
    restore_last_kept_state,
)
from mm.sources.workspace import (
    build_version_histories,
    enrich_elements,
    fetch_bbox,
    fetch_changeset_xml,
    fetch_changesets,
    fetch_notes,
    fetch_osm_xml,
    filter_actions_by_time,
    parse_notes,
    parse_osm_xml,
    parse_osmchange,
    resolve_way_geometry,
)


def parse_window(activity: dict[str, Any]) -> tuple[datetime, datetime]:
    """Parse an activity's UTC time window into timezone-aware datetimes."""

    def parse(value: str) -> datetime:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if dt.utcoffset() != timedelta(0):
            raise ValueError(f"activity timestamp is not UTC: {value!r}")
        return dt

    window = activity["time_window"]
    return parse(window["start"]), parse(window["end"])


def get_report_feature(config: dict[str, Any], name: str, default: Any) -> Any:
    """Return a report feature, with nested report values taking precedence."""
    report_config: dict[str, Any] = config.get("report") or {}
    if name in report_config:
        return report_config[name]
    return config.get(name, default)


def skip_setup_changesets(changesets: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Leave out workspace setup changesets and report how many were skipped.

    The message goes to stderr so ``--dry-run`` output stays valid JSON.
    """
    kept = [item for item in changesets if not is_setup_changeset(item)]
    skipped = len(changesets) - len(kept)
    if skipped:
        print(f"Skipped {skipped} workspace setup changeset(s).", file=sys.stderr)
    return kept


def _resolve_quest_definition_cache(event_dir: Path, activity_id: str) -> Path:
    """Find the event-level quest cache, falling back to a legacy activity cache."""
    candidates = (
        event_dir / "quest-definition.json",
        event_dir / "quest-definitions" / f"{activity_id}.json",
    )
    quest_cache = next((path for path in candidates if path.is_file()), None)
    if quest_cache is None:
        raise FileNotFoundError(
            f"No quest definition cache found for activity {activity_id!r}; "
            f"expected {candidates[0]}"
        )
    return quest_cache


def run_activity(
    config: dict[str, Any],
    activity: dict[str, Any],
    *,
    output_dir: Path,
    access_token: str,
    dry_run: bool = False,
    anonymize: bool = False,
    redact_note_content: bool = False,
    include_quest_answer_log: bool = False,
    include_setup_changesets: bool = False,
) -> dict[str, Any]:
    """Fetch, enrich, measure, and optionally write one activity report.

    The quest definition is deliberately loaded only from the event directory;
    normal report generation never reaches out to the quest repository. A shared
    event-level cache takes precedence, with legacy activity caches as fallback.

    Workspace setup changesets are skipped before download unless
    *include_setup_changesets* is set.
    """
    if activity.get("type") != "workspace":
        raise ValueError(f"unsupported activity type: {activity.get('type')!r}")

    event_dir = Path(config["_event_dir"])
    activity_id = activity["id"]
    quest_cache = _resolve_quest_definition_cache(event_dir, activity_id)
    quest_def = load_quest_definition(quest_cache)
    env = activity["environment"]

    window_start, window_end = parse_window(activity)
    workspace_id = activity["workspace_id"]
    bbox = fetch_bbox(env, workspace_id, access_token)
    snapshot = parse_osm_xml(fetch_osm_xml(env, workspace_id, bbox, access_token))
    metadata = fetch_changesets(
        env, workspace_id, window_start, window_end, access_token
    )
    if not include_setup_changesets:
        metadata = skip_setup_changesets(metadata)
    actions: list[tuple[str, Element]] = []
    for item in metadata:
        if "id" in item:
            changeset_xml = fetch_changeset_xml(
                env, workspace_id, int(item["id"]), access_token
            )
            actions.extend(
                filter_actions_by_time(
                    parse_osmchange(changeset_xml), window_start, window_end
                )
            )
    all_histories = build_version_histories(actions, quest_def=quest_def)

    # Other editors' changesets are still downloaded: their edits are the
    # baseline that shows which answers an allowed edit really changed.
    editors = activity.get("editors")
    disallowed_ids = {
        int(item["id"])
        for item in metadata
        if "id" in item and not is_editor_allowed(item, editors)
    }
    histories = drop_changesets(all_histories, disallowed_ids)
    if editors:
        snapshot = restore_last_kept_state(snapshot, histories)

    # Use the complete current snapshot for geometry and display state. The
    # event window is applied to individual changeset actions above; filtering
    # the snapshot by its current timestamp would omit elements edited again
    # after the event.
    elements = enrich_elements(snapshot, histories, quest_def=quest_def)
    resolve_way_geometry(elements, coordinate_source=snapshot)
    elements.extend(
        parse_notes(
            fetch_notes(env, workspace_id, access_token),
            window_start,
            window_end,
        )
    )
    elements.sort(key=lambda item: (item.get("type", ""), item.get("id", 0)))

    result = SourceResult(
        source_type="workspace",
        activity_id=activity_id,
        window_start=window_start,
        window_end=window_end,
        elements=elements,
    )
    stats = build_stats(
        result,
        quest_def=quest_def,
        showcase_photos=config.get("showcase_photos", []),
        pictures=get_report_feature(config, "pictures", []),
        quotes=get_report_feature(config, "quotes", []),
        slideshow_url=get_report_feature(config, "slideshow_url", None),
        video_url=get_report_feature(config, "video_url", None),
        event_dir=event_dir,
    )
    stats["event_id"] = config["id"]
    stats["event_name"] = config.get("name") or config["id"]
    stats["activity_label"] = activity.get("label") or activity_id
    if redact_note_content:
        stats["redact_note_content"] = True
    if include_quest_answer_log and not dry_run:
        rows = build_quest_answer_log_rows(
            all_histories,
            quest_def,
            event_id=config["id"],
            event_name=stats["event_name"],
            activity_id=activity_id,
            activity_label=stats["activity_label"],
            workspace_id=workspace_id,
        )
        stats["quest_answer_log"] = [
            row for row in rows if row["changeset_id"] not in disallowed_ids
        ]
    if anonymize:
        stats = anonymize_stats(stats)
    answer_log_rows = stats.pop("quest_answer_log", [])
    if not dry_run:
        event_id = config["id"]
        if include_quest_answer_log:
            write_quest_answer_log(
                answer_log_rows,
                output_dir,
                event_id,
                activity_id,
            )
        write_stats(stats, output_dir, event_id, activity["id"])
        write_report(
            render_report(stats, config, activity),
            output_dir,
            event_id,
            activity["id"],
        )
    return stats
