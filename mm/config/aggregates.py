"""Loading and validation for explicit aggregate report configurations."""

from __future__ import annotations

from pathlib import Path
from typing import Any, TypedDict, cast

import jsonschema

from mm.common.io import read_json
from mm.config.aggregate_schema import AGGREGATE_CONFIG_SCHEMA


class AggregateReport(TypedDict):
    """One exact event activity included in an aggregate."""

    event_id: str
    activity_id: str
    event_config: dict[str, Any]
    activity: dict[str, Any]


class AggregateConfig(TypedDict):
    """Validated aggregate configuration with resolved event references."""

    id: str
    title: str
    reports: list[AggregateReport]
    path: Path


def load_aggregate_configs(
    config_root: Path,
    event_configs: list[dict[str, Any]],
    *,
    required: bool = True,
) -> list[AggregateConfig]:
    """Load aggregate configs and resolve each report to a published event."""
    if not config_root.is_dir():
        if required:
            raise ValueError(
                f"aggregate config directory does not exist: {config_root}"
            )
        return []
    config_paths = sorted(config_root.glob("*.json"))
    if not config_paths and not required:
        return []

    events_by_id = {config["id"]: config for config in event_configs}
    configs: list[AggregateConfig] = []
    ids_to_paths: dict[str, Path] = {}

    for config_path in config_paths:
        config = read_json(config_path)
        try:
            jsonschema.validate(config, AGGREGATE_CONFIG_SCHEMA)
        except jsonschema.ValidationError as exc:
            location = "".join(f"[{item}]" for item in exc.absolute_path)
            field = f"{location}: " if location else ""
            raise ValueError(f"{config_path}: {field}{exc.message}") from exc

        report_id = config["id"]
        if config_path.stem != report_id:
            raise ValueError(
                f"{config_path}: filename must match aggregate id {report_id!r}"
            )
        if report_id in ids_to_paths:
            raise ValueError(
                f"duplicate aggregate id {report_id!r} in "
                f"{ids_to_paths[report_id]} and {config_path}"
            )

        title = config.get("title")
        if not isinstance(title, str) or not title.strip():
            raise ValueError(f"{config_path}: title must be a non-empty string")

        reports = config.get("reports")
        if not isinstance(reports, list) or not reports:
            raise ValueError(f"{config_path}: reports must be a non-empty array")
        resolved_reports: list[AggregateReport] = []
        seen_reports: set[tuple[str, str]] = set()
        for index, report in enumerate(cast(list[Any], reports), start=1):
            if not isinstance(report, dict):
                raise ValueError(
                    f"{config_path}: reports[{index}] must contain only "
                    "event_id and activity_id"
                )
            report = cast(dict[Any, Any], report)
            if set(report) != {"event_id", "activity_id"}:
                raise ValueError(
                    f"{config_path}: reports[{index}] must contain only "
                    "event_id and activity_id"
                )
            event_id = report.get("event_id")
            activity_id = report.get("activity_id")
            if not isinstance(event_id, str) or not event_id.strip():
                raise ValueError(
                    f"{config_path}: reports[{index}].event_id must be a "
                    "non-empty string"
                )
            if not isinstance(activity_id, str) or not activity_id.strip():
                raise ValueError(
                    f"{config_path}: reports[{index}].activity_id must be a "
                    "non-empty string"
                )
            identity = (event_id, activity_id)
            if identity in seen_reports:
                raise ValueError(
                    f"{config_path}: duplicate report {event_id!r}/{activity_id!r}"
                )
            seen_reports.add(identity)

            event_config = events_by_id.get(event_id)
            if event_config is None:
                raise ValueError(
                    f"{config_path}: reports[{index}] references unknown or "
                    f"unpublished event {event_id!r}"
                )
            activity = next(
                (
                    activity
                    for activity in event_config["activities"]
                    if activity["id"] == activity_id
                ),
                None,
            )
            if activity is None:
                raise ValueError(
                    f"{config_path}: reports[{index}] references unknown "
                    f"activity {activity_id!r} in event {event_id!r}"
                )
            resolved_reports.append(
                {
                    "event_id": event_id,
                    "activity_id": activity_id,
                    "event_config": event_config,
                    "activity": activity,
                }
            )

        ids_to_paths[report_id] = config_path
        configs.append(
            {
                "id": report_id,
                "title": title.strip(),
                "reports": resolved_reports,
                "path": config_path,
            }
        )

    if required and not configs:
        raise ValueError(f"no aggregate JSON configs found under {config_root}")
    return configs
