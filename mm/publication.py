"""Prepare and approve local report publication snapshots."""

from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
import tomllib
from dataclasses import dataclass
from datetime import date, datetime, timezone
from math import isfinite
from pathlib import Path
from statistics import median
from typing import Any, TypeGuard, cast

from mm.common.io import read_json, require_safe_path_component, write_json, write_text
from mm.config.aggregates import AggregateConfig, load_aggregate_configs
from mm.config.loader import ConfigError, load_event_config
from mm.outputs import html_report

_FULL_SHA = re.compile(r"^[0-9A-Fa-f]{40,64}$")
PRIVACY_AFFIRMATION = (
    "Yes, I checked these and confirmed there is nothing that needs "
    "redaction or anonymization."
)


class PublicationError(RuntimeError):
    """A publication operation could not be completed safely."""


@dataclass(frozen=True)
class PreparedPublication:
    """Details for one locally prepared beta snapshot."""

    sha: str
    staging_directory: Path | None
    beta_parent_sha: str | None
    commit_created: bool


def project_version(repo_root: Path) -> str:
    """Read and validate the project version from pyproject.toml."""
    data = tomllib.loads((repo_root / "pyproject.toml").read_text(encoding="utf-8"))
    version = data.get("project", {}).get("version")
    if not isinstance(version, str) or not version.strip():
        raise PublicationError("pyproject.toml must define a non-empty project version")
    return version.strip()


def versioned_output_root(repo_root: Path) -> Path:
    """Return the local output root for the current project version."""
    return repo_root / "local-output" / f"v{project_version(repo_root)}"


def default_anonymized_root(repo_root: Path) -> Path:
    """Return the default local anonymized report root for this source version."""
    return versioned_output_root(repo_root) / "anonymized"


def run_git(
    repo_root: Path,
    arguments: list[str],
    *,
    check: bool = True,
) -> subprocess.CompletedProcess[str]:
    """Run git with a repository-local working directory."""
    completed = subprocess.run(
        ["git", "-C", str(repo_root), *arguments],
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if check and completed.returncode != 0:
        detail = completed.stderr.strip() or completed.stdout.strip()
        raise PublicationError(
            f"git {' '.join(arguments)} failed" + (f": {detail}" if detail else "")
        )
    return completed


def full_sha(value: object) -> str:
    """Require a full hexadecimal Git commit ID."""
    if not isinstance(value, str) or not _FULL_SHA.fullmatch(value):
        raise PublicationError("expected a full hexadecimal Git commit SHA")
    return value.lower()


def _is_json_object(value: object) -> TypeGuard[dict[str, Any]]:
    """Narrow decoded JSON to an object with string keys."""
    if not isinstance(value, dict):
        return False
    object_items = cast(dict[object, object], value)
    return all(isinstance(key, str) for key in object_items)


def _published_event_configs(repo_root: Path) -> list[dict[str, Any]]:
    """Load published event configs in deterministic path order."""
    config_root = repo_root / "configs" / "events"
    configs: list[dict[str, Any]] = []
    ids_to_paths: dict[str, Path] = {}

    for config_path in sorted(config_root.rglob("event.json")):
        relative_parts = config_path.relative_to(config_root).parts[:-1]
        if any(part.casefold() == "template" for part in relative_parts):
            continue
        try:
            config = load_event_config(config_path)
        except (ConfigError, OSError) as exc:
            raise PublicationError(f"could not load {config_path}: {exc}") from exc
        if config.get("publish", True) is False:
            continue
        event_id = config["id"]
        if event_id in ids_to_paths:
            raise PublicationError(
                f"duplicate event id {event_id!r} in "
                f"{ids_to_paths[event_id]} and {config_path}"
            )
        ids_to_paths[event_id] = config_path
        configs.append(config)

    if not configs:
        raise PublicationError(f"no event.json configs found under {config_root}")
    return configs


def _published_aggregate_configs(
    repo_root: Path,
    event_configs: list[dict[str, Any]],
) -> list[AggregateConfig]:
    """Load aggregate configs and wrap validation errors for publication."""
    config_root = repo_root / "configs" / "aggregates"
    try:
        return load_aggregate_configs(
            config_root,
            event_configs,
            required=False,
        )
    except (FileNotFoundError, OSError, ValueError, KeyError) as exc:
        raise PublicationError(f"could not load aggregate configs: {exc}") from exc


def _event_report_path(config: dict[str, Any], activity: dict[str, Any]) -> str:
    event_id = require_safe_path_component(config["id"], "event id")
    activity_id = require_safe_path_component(activity["id"], "activity id")
    if len(config["activities"]) == 1:
        return f"events/{event_id}/index.html"
    return f"events/{event_id}/{activity_id}/index.html"


def _read_anonymized_stats(
    stats_path: Path,
    *,
    event_id: str,
    activity_id: str,
) -> dict[str, Any]:
    """Read one report's stats, requiring the anonymized version."""
    try:
        stats = read_json(stats_path)
    except (OSError, ValueError) as exc:
        raise PublicationError(
            f"could not read anonymized stats for event {event_id!r}, "
            f"activity {activity_id!r}: {exc}"
        ) from exc
    if not _is_json_object(stats) or stats.get("anonymized") is not True:
        raise PublicationError(
            f"anonymized stats are required for event {event_id!r}, "
            f"activity {activity_id!r}"
        )
    return stats


def _event_map_feature(
    stats: dict[str, Any],
    *,
    event_id: str,
    activity_id: str,
    event_name: str,
    activity_name: str,
    href: str,
) -> dict[str, Any] | None:
    """Create one coarse map feature from an anonymized report's markers."""
    markers_value: object = stats.get("markers")
    if not isinstance(markers_value, list):
        raise PublicationError(
            f"anonymized stats have no marker list for event {event_id!r}, "
            f"activity {activity_id!r}"
        )
    markers = cast(list[object], markers_value)

    coordinates: list[tuple[float, float]] = []
    for marker in markers:
        if not _is_json_object(marker):
            continue
        latitude = marker.get("lat")
        longitude = marker.get("lon")
        if (
            isinstance(latitude, bool)
            or not isinstance(latitude, (int, float))
            or isinstance(longitude, bool)
            or not isinstance(longitude, (int, float))
        ):
            continue
        try:
            latitude_value = float(latitude)
            longitude_value = float(longitude)
        except OverflowError:
            continue
        if (
            not isfinite(latitude_value)
            or not isfinite(longitude_value)
            or not -90 <= latitude_value <= 90
            or not -180 <= longitude_value <= 180
        ):
            continue
        coordinates.append((latitude_value, longitude_value))

    if not coordinates:
        return None

    latitude = round(median([point[0] for point in coordinates]), 3)
    longitude = round(median([point[1] for point in coordinates]), 3)
    label = (
        activity_name
        if activity_name == event_name or activity_name.startswith(f"{event_name} (")
        else f"{event_name} ({activity_name})"
    )
    return {
        "type": "Feature",
        "geometry": {
            "type": "Point",
            "coordinates": [longitude, latitude],
        },
        "properties": {
            "eventName": event_name,
            "activityName": activity_name,
            "label": label,
            "href": href,
        },
    }


def publication_allowlist(
    repo_root: Path,
    anonymized_root: Path,
) -> tuple[list[tuple[Path, str]], list[str]]:
    """Discover configured anonymized HTML inputs and expected snapshot paths."""
    configs = _published_event_configs(repo_root)

    discovered: list[tuple[Path, str]] = []
    event_records: list[tuple[dict[str, Any], dict[str, Any]]] = []
    for config in configs:
        event_id = require_safe_path_component(config["id"], "event id")
        for activity in config["activities"]:
            activity_id = require_safe_path_component(activity["id"], "activity id")
            relative = _event_report_path(config, activity)
            source = anonymized_root / "events" / event_id / activity_id / "index.html"
            discovered.append((source, relative))
            event_records.append((config, activity))

    aggregate_configs = _published_aggregate_configs(repo_root, configs)
    for aggregate_config in aggregate_configs:
        aggregate_id = require_safe_path_component(
            aggregate_config["id"], "aggregate id"
        )
        relative = f"aggregates/{aggregate_id}/index.html"
        source = anonymized_root / "aggregates" / aggregate_id / "index.html"
        discovered.append((source, relative))

    expected_paths = [relative for _, relative in discovered]
    expected_paths.extend(["index.html", "golden-sample/index.html", ".nojekyll"])
    return discovered, expected_paths


def _publication_index(
    repo_root: Path,
    anonymized_root: Path,
) -> str:
    """Render the public landing page from anonymized reports and configs."""
    configs = _published_event_configs(repo_root)
    event_links: list[dict[str, Any]] = []
    aggregate_links: list[dict[str, Any]] = []
    answers_by_report: dict[tuple[str, str], int] = {}
    map_features: list[dict[str, Any]] = []
    event_dates_by_id: dict[str, date] = {}

    for config in configs:
        event_id = require_safe_path_component(config["id"], "event id")
        event_name = str(config.get("name") or event_id)
        event_date = date.fromisoformat(config["date"])
        event_dates_by_id[event_id] = event_date
        for activity in config["activities"]:
            activity_id = require_safe_path_component(activity["id"], "activity id")
            activity_name = str(activity.get("label") or activity_id)
            relative = _event_report_path(config, activity)
            stats = _read_anonymized_stats(
                anonymized_root / "events" / event_id / activity_id / "stats.json",
                event_id=event_id,
                activity_id=activity_id,
            )
            questions_answered = sum(
                category["total"] for category in stats.get("questions_answered") or []
            )
            answers_by_report[event_id, activity_id] = questions_answered
            event_links.append(
                {
                    "href": relative,
                    "event_name": event_name,
                    "activity_name": activity_name,
                    "questions_answered": questions_answered,
                    "date_iso": event_date.isoformat(),
                    "date_label": (
                        f"{event_date:%b} {event_date.day}, {event_date.year}"
                    ),
                }
            )
            feature = _event_map_feature(
                stats,
                event_id=event_id,
                activity_id=activity_id,
                event_name=event_name,
                activity_name=activity_name,
                href=relative,
            )
            if feature is not None:
                map_features.append(feature)
    event_links.sort(key=lambda report: report["date_iso"], reverse=True)

    for aggregate_config in _published_aggregate_configs(repo_root, configs):
        aggregate_id = require_safe_path_component(
            aggregate_config["id"], "aggregate id"
        )
        latest_event_date = max(
            event_dates_by_id[report["event_id"]]
            for report in aggregate_config["reports"]
        )
        aggregate_links.append(
            {
                "href": f"aggregates/{aggregate_id}/index.html",
                "title": aggregate_config["title"],
                "questions_answered": sum(
                    answers_by_report[report["event_id"], report["activity_id"]]
                    for report in aggregate_config["reports"]
                ),
                "date_iso": latest_event_date.isoformat(),
                "date_label": (
                    f"{latest_event_date:%b} "
                    f"{latest_event_date.day}, {latest_event_date.year}"
                ),
            }
        )
    aggregate_links.sort(key=lambda report: report["date_iso"], reverse=True)

    return html_report._render_template(
        "main_index.html",
        template_dir=None,
        page_title="Mapping Momentum | Public report library",
        app_version=project_version(repo_root),
        event_links=event_links,
        aggregate_links=aggregate_links,
        questions_answered_total=sum(answers_by_report.values()),
        event_map_data={
            "type": "FeatureCollection",
            "features": map_features,
        },
    )


def _generate_golden_sample(repo_root: Path, staging_dir: Path) -> None:
    """Generate the deterministic anonymized maximal sample into staging."""
    from example.run_offline import run_offline

    golden_output = staging_dir / ".golden-output"
    _, report_path = run_offline(
        repo_root / "example" / "maximal",
        golden_output,
        anonymize=True,
    )
    destination = staging_dir / "golden-sample" / "index.html"
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(report_path, destination)
    shutil.rmtree(golden_output)


def _safe_staging_copy(
    source: Path,
    staging_dir: Path,
    relative: str,
) -> None:
    """Copy one allowlisted HTML file without following symlinks."""
    if source.is_symlink():
        raise PublicationError(f"publication input is a symlink: {source}")
    if not source.is_file():
        raise PublicationError(f"missing publication input: {source}")

    destination = staging_dir / Path(relative)
    resolved_destination = destination.resolve()
    resolved_staging = staging_dir.resolve()
    try:
        resolved_destination.relative_to(resolved_staging)
    except ValueError as exc:
        raise PublicationError(
            f"publication destination escapes staging: {relative}"
        ) from exc
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, destination)


def _validate_staging_allowlist(
    staging_dir: Path,
    expected_allowlist: set[str],
) -> None:
    """Reject missing, unexpected, symlink, and non-file staged entries."""
    entries = list(staging_dir.rglob("*"))
    symlinks = [
        path.relative_to(staging_dir).as_posix()
        for path in entries
        if path.is_symlink()
    ]
    if symlinks:
        raise PublicationError(
            "publication staging contains symlinks: " + ", ".join(sorted(symlinks))
        )
    non_files = [
        path.relative_to(staging_dir).as_posix()
        for path in entries
        if path.exists() and not path.is_dir() and not path.is_file()
    ]
    if non_files:
        raise PublicationError(
            "publication staging contains unsupported entries: "
            + ", ".join(sorted(non_files))
        )
    staged_files = {
        path.relative_to(staging_dir).as_posix() for path in entries if path.is_file()
    }
    if staged_files != expected_allowlist:
        missing = sorted(expected_allowlist - staged_files)
        unexpected = sorted(staged_files - expected_allowlist)
        raise PublicationError(
            "publication staging allowlist mismatch"
            + (f"; missing: {', '.join(missing)}" if missing else "")
            + (f"; unexpected: {', '.join(unexpected)}" if unexpected else "")
        )


def _remove_worktree_contents(worktree: Path) -> None:
    """Remove a worktree's entire tracked and untracked tree, not the worktree."""
    for child in worktree.iterdir():
        if child.name == ".git":
            continue
        if child.is_symlink() or child.is_file():
            child.unlink()
        elif child.is_dir():
            shutil.rmtree(child)


def _remote_sha(repo_root: Path, branch: str) -> str | None:
    """Read a remote branch SHA without guessing on a missing ref."""
    result = run_git(
        repo_root,
        ["ls-remote", "--heads", "origin", f"refs/heads/{branch}"],
        check=True,
    )
    line = result.stdout.strip()
    if not line:
        return None
    return line.split(None, 1)[0]


def _is_ancestor(
    repo_root: Path,
    ancestor_sha: str,
    descendant_sha: str,
) -> bool:
    result = run_git(
        repo_root,
        ["merge-base", "--is-ancestor", ancestor_sha, descendant_sha],
        check=False,
    )
    if result.returncode not in (0, 1):
        detail = result.stderr.strip() or result.stdout.strip()
        raise PublicationError(
            "could not compare Git ancestry" + (f": {detail}" if detail else "")
        )
    return result.returncode == 0


def prepare_publication(
    repo_root: Path,
    anonymized_root: Path,
    *,
    remote_name: str = "origin",
) -> PreparedPublication:
    """Build and commit an allowlisted public snapshot against remote beta."""
    repo_root = repo_root.resolve()
    anonymized_root = anonymized_root.resolve()

    if remote_name != "origin":
        raise PublicationError("publication preparation requires the 'origin' remote")

    discovered, expected_paths = publication_allowlist(
        repo_root,
        anonymized_root,
    )

    output_root = versioned_output_root(repo_root)
    output_root.mkdir(parents=True, exist_ok=True)
    candidate_directory: Path | None = None

    with tempfile.TemporaryDirectory(
        prefix="mapping-momentum-publish-",
        dir=output_root,
    ) as temp_name:
        temp_root = Path(temp_name)
        staging_dir = temp_root / "staging"
        staging_dir.mkdir()

        for source, relative in discovered:
            _safe_staging_copy(source, staging_dir, relative)

        _generate_golden_sample(repo_root, staging_dir)
        write_text(
            staging_dir / "index.html",
            _publication_index(repo_root, anonymized_root),
        )
        write_text(staging_dir / ".nojekyll", "")

        _validate_staging_allowlist(staging_dir, set(expected_paths))

        remote_beta = _remote_sha(repo_root, "beta")
        worktree = temp_root / "beta-worktree"
        beta_parent_sha: str | None = None
        worktree_added = False
        try:
            if remote_beta:
                run_git(
                    repo_root,
                    ["fetch", "origin", "+refs/heads/beta:refs/remotes/origin/beta"],
                )
                beta_parent_sha = (
                    run_git(
                        repo_root,
                        ["rev-parse", "refs/remotes/origin/beta"],
                    )
                    .stdout.strip()
                    .lower()
                )
                run_git(
                    repo_root,
                    ["worktree", "add", "--detach", str(worktree), "origin/beta"],
                )
                worktree_added = True
            else:
                run_git(
                    repo_root,
                    ["worktree", "add", "--detach", str(worktree), "HEAD"],
                )
                worktree_added = True
                run_git(
                    worktree,
                    ["switch", "--orphan", "beta-candidate"],
                    check=True,
                )

            _remove_worktree_contents(worktree)
            for staged in staging_dir.rglob("*"):
                if staged.is_symlink():
                    raise PublicationError(f"refusing staged symlink: {staged}")
                if not staged.is_file():
                    continue
                relative = staged.relative_to(staging_dir)
                destination = worktree / relative
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(staged, destination)

            run_git(worktree, ["add", "-A"])
            diff = run_git(
                worktree,
                ["diff", "--cached", "--quiet"],
                check=False,
            )
            commit_created = diff.returncode == 1
            if commit_created:
                run_git(
                    worktree,
                    [
                        "-c",
                        "user.name=Mapping Momentum Publisher",
                        "-c",
                        "user.email=223556219+Copilot@users.noreply.github.com",
                        "commit",
                        "-m",
                        "publish: update report snapshot",
                        "-m",
                        "Co-authored-by: Copilot "
                        "<223556219+Copilot@users.noreply.github.com>",
                    ],
                )

            sha = run_git(worktree, ["rev-parse", "HEAD"]).stdout.strip()
            sha = full_sha(sha)
            run_git(
                repo_root,
                ["update-ref", "refs/heads/beta-candidate", sha],
            )

            candidate_directory = output_root / "publication-candidates" / sha
            candidate_directory.mkdir(parents=True, exist_ok=True)
            write_json(
                candidate_directory / "candidate.json",
                {
                    "sha": sha,
                    "beta_parent_sha": beta_parent_sha,
                    "commit_created": commit_created,
                    "prepared_at": datetime.now(timezone.utc).isoformat(),
                },
            )
        finally:
            if worktree_added:
                run_git(
                    repo_root,
                    ["worktree", "remove", "--force", str(worktree)],
                    check=False,
                )

    return PreparedPublication(
        sha=sha,
        staging_directory=candidate_directory,
        beta_parent_sha=beta_parent_sha,
        commit_created=commit_created,
    )


def candidate_check_path(repo_root: Path, sha: str) -> Path:
    """Return the local report-check result path for an exact SHA."""
    sha = full_sha(sha)
    return versioned_output_root(repo_root) / "report-checks" / sha / "result.json"


def read_successful_check(repo_root: Path, sha: str) -> dict[str, Any]:
    """Read a report-check result and require success for the exact SHA."""
    sha = full_sha(sha)
    path = candidate_check_path(repo_root, sha)
    if not path.is_file():
        raise PublicationError(f"no report check result found for {sha}: {path}")
    try:
        result_value: object = read_json(path)
    except (OSError, ValueError) as exc:
        raise PublicationError(
            f"could not read report check result {path}: {exc}"
        ) from exc
    if not _is_json_object(result_value):
        raise PublicationError(f"report check result must be a JSON object: {path}")
    result = result_value
    if result.get("sha") != sha:
        raise PublicationError(
            f"report check result was bound to {result.get('sha')!r}, not {sha}"
        )
    if result.get("success") is not True:
        raise PublicationError(f"report checks did not succeed for {sha}")
    return result


def approve_and_push_publication(
    repo_root: Path,
    sha: str,
    *,
    affirmation: str,
    remote_name: str = "origin",
) -> str:
    """Require exact-SHA checks and an explicit approval before beta push."""
    repo_root = repo_root.resolve()
    sha = full_sha(sha)
    if affirmation != PRIVACY_AFFIRMATION:
        raise PublicationError(
            "publication approval requires the exact privacy affirmation; "
            "no beta push was made"
        )
    if remote_name != "origin":
        raise PublicationError("publication approval requires the 'origin' remote")

    read_successful_check(repo_root, sha)
    cat_file = run_git(
        repo_root,
        ["cat-file", "-e", f"{sha}^{{commit}}"],
        check=False,
    )
    if cat_file.returncode != 0:
        raise PublicationError(f"{sha} does not resolve to a local commit")

    candidate_ref = run_git(
        repo_root,
        ["rev-parse", "--verify", "refs/heads/beta-candidate"],
        check=False,
    )
    if candidate_ref.returncode != 0:
        raise PublicationError("the local beta-candidate ref is missing; prepare again")
    candidate_sha = candidate_ref.stdout.strip().lower()
    if candidate_sha != sha:
        raise PublicationError(
            f"approval SHA {sha} is not the current beta candidate {candidate_sha}"
        )

    candidate_path = (
        versioned_output_root(repo_root)
        / "publication-candidates"
        / sha
        / "candidate.json"
    )
    try:
        candidate_value: object = read_json(candidate_path)
    except (OSError, ValueError) as exc:
        raise PublicationError(
            f"could not read candidate metadata {candidate_path}: {exc}"
        ) from exc
    if not _is_json_object(candidate_value) or candidate_value.get("sha") != sha:
        raise PublicationError(f"candidate metadata is not bound to reviewed SHA {sha}")
    candidate = candidate_value
    beta_parent_sha: object = candidate.get("beta_parent_sha")
    if beta_parent_sha is not None:
        beta_parent_sha = full_sha(beta_parent_sha)

    fetch = run_git(
        repo_root,
        ["fetch", "origin", "+refs/heads/beta:refs/remotes/origin/beta"],
        check=False,
    )
    remote_beta = _remote_sha(repo_root, "beta")
    if remote_beta is None:
        if fetch.returncode != 0 and "couldn't find remote ref beta" not in (
            fetch.stderr
        ):
            detail = fetch.stderr.strip() or fetch.stdout.strip()
            raise PublicationError(
                "could not fetch remote beta" + (f": {detail}" if detail else "")
            )
        if beta_parent_sha is not None:
            raise PublicationError(
                "remote beta branch disappeared during approval; prepare again"
            )
    else:
        remote_beta = remote_beta.lower()
        if beta_parent_sha is None:
            raise PublicationError(
                "remote beta appeared after preparation; reprepare before pushing"
            )
        if remote_beta != beta_parent_sha:
            if not _is_ancestor(repo_root, remote_beta, sha):
                raise PublicationError(
                    "remote beta has advanced since preparation; "
                    "reprepare before pushing"
                )
        elif not _is_ancestor(repo_root, beta_parent_sha, sha):
            raise PublicationError(
                "beta candidate is not based on the reviewed beta parent"
            )

    run_git(
        repo_root,
        ["push", "origin", f"{sha}:refs/heads/beta"],
    )
    verified_remote = _remote_sha(repo_root, "beta")
    if verified_remote is None or verified_remote.lower() != sha:
        raise PublicationError(
            "beta push completed but remote verification did not match "
            f"the reviewed SHA {sha}"
        )

    record_directory = versioned_output_root(repo_root) / "published"
    record_directory.mkdir(parents=True, exist_ok=True)
    record_path = record_directory / f"{sha}.json"
    write_json(
        record_path,
        {
            "sha": sha,
            "remote": remote_name,
            "branch": "beta",
            "pushed_at": datetime.now(timezone.utc).isoformat(),
            "privacy_review_confirmed": True,
        },
    )
    return sha
