"""
mm.cli — subcommand definitions for the Mapping Momentum CLI.

Entry point: the ``mapping-momentum`` console script delegates to ``run_cli``.
"""

from __future__ import annotations

import argparse
import builtins
import getpass
import json
import os
import shutil
import sys
import tempfile
import warnings
from pathlib import Path
from typing import Any, cast

from mm.config.schema import SLUG_PATTERN
from mm.outputs.quest_answer_log import QUEST_ANSWER_LOG_FILENAME
from mm.sources.workspace import authenticate


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="mapping-momentum",
        description="Generate statistics and HTML reports for mapping events.",
    )
    subparsers = parser.add_subparsers(dest="command", metavar="COMMAND")
    subparsers.required = True

    # --- event subcommand ---
    event_parser = subparsers.add_parser(
        "event",
        help="Generate a report for one event (directory or event.json).",
    )
    event_parser.add_argument(
        "--config",
        required=True,
        metavar="PATH",
        help="Path to the event directory or its event.json file.",
    )

    capture_parser = subparsers.add_parser(
        "capture",
        help="Capture raw Workspace responses for an offline fixture.",
    )
    capture_parser.add_argument("--config", required=True, metavar="PATH")
    capture_parser.add_argument("--activity-id", required=True, metavar="ID")
    capture_parser.add_argument("--fixture-name", required=True, metavar="NAME")
    event_parser.add_argument(
        "--output-dir",
        default="local-output",
        metavar="PATH",
        help="Root directory for generated output (default: local-output/).",
    )
    event_parser.add_argument(
        "--render-from-stats",
        metavar="PATH",
        help=(
            "Render index.html from an existing stats.json without fetching "
            "live data.  Useful for re-rendering after template changes."
        ),
    )
    event_parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print stats to stdout without writing any files.",
    )
    event_parser.add_argument(
        "-a",
        "--anonymize",
        action="store_true",
        help="Replace participant names with anonymous labels in report output.",
    )
    event_parser.add_argument(
        "--redact-note-content",
        action="store_true",
        help=(
            "Hide note text in anonymized output; note markers and locations "
            "remain visible. Overrides the event config for this run."
        ),
    )
    event_parser.add_argument(
        "--quest-answer-log",
        action="store_true",
        help=(
            "Write a CSV log of quest-answer changes for each activity. "
            "No CSV is written with --dry-run."
        ),
    )

    event_parser.add_argument(
        "--include-setup-changesets",
        action="store_true",
        help=(
            "Include changesets that imported or merged data into the "
            "workspace. They are skipped by default."
        ),
    )
    capture_parser.add_argument(
        "--include-setup-changesets",
        action="store_true",
        help=(
            "Include changesets that imported or merged data into the "
            "workspace. They are skipped by default."
        ),
    )

    aggregate_parser = subparsers.add_parser(
        "aggregate",
        help="Create an aggregate report from existing non-anonymized reports.",
    )
    aggregate_parser.add_argument(
        "--reports",
        required=True,
        nargs="+",
        metavar="PATH",
        help="Stats.json files or report directories to aggregate.",
    )
    aggregate_parser.add_argument(
        "--report-id",
        required=True,
        metavar="ID",
        help="Lowercase slug used for the aggregate output directory.",
    )
    aggregate_parser.add_argument(
        "--title",
        default="Aggregate Contribution Report",
        metavar="TEXT",
        help="Title for the aggregate HTML report.",
    )
    aggregate_parser.add_argument(
        "--output-dir",
        default="local-output",
        metavar="PATH",
        help="Root output directory (default: local-output/).",
    )
    aggregate_parser.add_argument(
        "-a",
        "--anonymize",
        action="store_true",
        help="Anonymize merged contributor identities in the aggregate output.",
    )

    publish_parser = subparsers.add_parser(
        "publish",
        help="Prepare, check, or approve a public GitHub Pages snapshot.",
    )
    publish_subparsers = publish_parser.add_subparsers(
        dest="publish_command",
        metavar="PUBLISH_COMMAND",
    )
    publish_subparsers.required = True

    prepare_parser = publish_subparsers.add_parser(
        "prepare",
        help="Create a local beta snapshot commit from anonymized reports.",
    )
    prepare_parser.add_argument(
        "--anonymized-root",
        type=Path,
        help="Anonymized HTML root (default: local-output/v<VERSION>/anonymized).",
    )

    check_parser = publish_subparsers.add_parser(
        "check",
        help="Run report contract, accessibility, export, and screenshot checks.",
    )
    check_parser.add_argument(
        "--sha",
        required=True,
        metavar="SHA",
        help="Full hexadecimal SHA of the prepared beta commit.",
    )

    approve_parser = publish_subparsers.add_parser(
        "approve",
        help="Push an exact, checked SHA to the beta branch.",
    )
    approve_parser.add_argument(
        "--sha",
        required=True,
        metavar="SHA",
        help="Full hexadecimal SHA of the prepared beta commit.",
    )

    # --- capture-quests subcommand ---
    cq_parser = subparsers.add_parser(
        "capture-quests",
        help=(
            "Fetch and cache quest definitions for all workspace activities "
            "in an event config.  The only networked path for quest definitions."
        ),
    )
    cq_parser.add_argument(
        "--config",
        required=True,
        metavar="PATH",
        help="Path to the event directory or its event.json file.",
    )

    return parser


def run_cli(argv: list[str] | None = None) -> int:
    """Parse *argv* and dispatch the requested subcommand.

    Returns the process exit code (0 = success, non-zero = failure).
    This function is imported and called by generate-stats.py.
    """
    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.command == "event":
        return _cmd_event(args)
    if args.command == "aggregate":
        return _cmd_aggregate(args)
    if args.command == "publish":
        return _cmd_publish(args)
    if args.command == "capture-quests":
        return _cmd_capture_quests(args)
    if args.command == "capture":
        return _cmd_capture(args)

    # Should be unreachable given subparsers.required = True, but be safe.
    parser.print_help()
    return 1


def _get_access_token(environment: str) -> str:
    """Authenticate from a complete environment pair or secure prompts."""
    username_var = f"MM_TDEI_USERNAME_{environment.upper()}"
    password_var = f"MM_TDEI_PASSWORD_{environment.upper()}"
    has_username = username_var in os.environ
    has_password = password_var in os.environ

    if has_username != has_password:
        raise ValueError(f"{username_var} and {password_var} must be set together.")

    if has_username:
        username = os.environ[username_var].strip()
        password = os.environ[password_var]
        if not username:
            raise ValueError(f"Environment variable {username_var} cannot be empty.")
        if not password:
            raise ValueError(f"Environment variable {password_var} cannot be empty.")
    else:
        if not (sys.stdin.isatty() and sys.stdout.isatty() and sys.stderr.isatty()):
            raise ValueError(
                "TDEI credentials require an interactive terminal or both "
                f"{username_var} and {password_var} environment variables."
            )

        try:
            username = input(f"TDEI {environment} username: ").strip()
        except EOFError as exc:
            raise ValueError("No TDEI username was entered.") from exc
        if not username:
            raise ValueError("TDEI username cannot be empty.")

        try:
            with warnings.catch_warnings():
                warnings.simplefilter("error", getpass.GetPassWarning)
                password = getpass.getpass(f"TDEI {environment} password: ")
        except getpass.GetPassWarning as exc:
            raise ValueError(
                "Cannot read the TDEI password without echo; "
                "use an interactive terminal."
            ) from exc
        except EOFError as exc:
            raise ValueError("No TDEI password was entered.") from exc
        if not password:
            raise ValueError("TDEI password cannot be empty.")

    return authenticate(environment, username, password)


def _cmd_event(args: argparse.Namespace) -> int:
    """Handle the ``event`` subcommand.

    When ``--render-from-stats`` is given, renders index.html from an existing
    stats.json without any network calls (useful for testing the template).

    Otherwise runs the complete fetch → enrich → metrics → render pipeline.
    """
    from mm.config.loader import ConfigError, load_event_config

    config_path = Path(args.config)
    if not config_path.exists():
        print(f"error: config path not found: {config_path}", file=sys.stderr)
        return 1

    try:
        config = load_event_config(config_path)
    except (ConfigError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    event_id: str = config["id"]
    output_dir = Path(getattr(args, "output_dir", "local-output"))

    # --render-from-stats: re-render HTML from an existing stats.json
    render_from = getattr(args, "render_from_stats", None)
    anonymize = bool(getattr(args, "anonymize", False))
    redact_note_content = bool(
        config.get("redact_note_content", False)
        or getattr(args, "redact_note_content", False)
    )
    include_quest_answer_log = bool(getattr(args, "quest_answer_log", False))
    if render_from:
        if include_quest_answer_log:
            print(
                "error: --quest-answer-log requires a normal event run and "
                "cannot be used with --render-from-stats",
                file=sys.stderr,
            )
            return 1
        return _render_from_stats(
            config,
            Path(render_from),
            output_dir,
            event_id,
            anonymize=anonymize,
            redact_note_content=redact_note_content,
        )

    from mm.pipeline import run_activity

    try:
        access_tokens: dict[str, str] = {}
        for activity in config["activities"]:
            environment = activity["environment"]
            if environment not in access_tokens:
                access_tokens[environment] = _get_access_token(environment)
            stats = run_activity(
                config,
                activity,
                output_dir=output_dir,
                access_token=access_tokens[environment],
                dry_run=bool(getattr(args, "dry_run", False)),
                anonymize=anonymize,
                redact_note_content=redact_note_content,
                include_quest_answer_log=include_quest_answer_log,
                include_setup_changesets=bool(
                    getattr(args, "include_setup_changesets", False)
                ),
            )
            if getattr(args, "dry_run", False):
                print(json.dumps(stats, indent=2, ensure_ascii=False))
            else:
                print(
                    "Report written to "
                    f"{output_dir / 'events' / event_id / activity['id']}"
                )
                if include_quest_answer_log:
                    answer_log_path = (
                        output_dir
                        / "events"
                        / event_id
                        / activity["id"]
                        / QUEST_ANSWER_LOG_FILENAME
                    )
                    print(f"Quest answer log written to {answer_log_path}")
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


def _confirm_beta_publication(sha: str) -> bool:
    """Prompt interactively before publishing a reviewed beta snapshot."""
    from mm.publication import PRIVACY_AFFIRMATION, PublicationError

    if not (sys.stdin.isatty() and sys.stdout.isatty() and sys.stderr.isatty()):
        raise PublicationError(
            "beta publication approval requires an interactive terminal"
        )

    try:
        answer = builtins.input(
            f"Reviewed beta SHA: {sha}\n"
            f"Type the following exactly before the public beta push:\n"
            f"{PRIVACY_AFFIRMATION}\n> "
        )
    except EOFError, KeyboardInterrupt:
        return False
    return answer == PRIVACY_AFFIRMATION


def _cmd_publish(args: argparse.Namespace) -> int:
    """Prepare, check, or approve a public report snapshot."""
    from mm.common.io import write_json
    from mm.publication import (
        PRIVACY_AFFIRMATION,
        PublicationError,
        approve_and_push_publication,
        candidate_check_path,
        default_anonymized_root,
        prepare_publication,
        read_successful_check,
    )

    repo_root = Path(__file__).resolve().parents[1]

    if args.publish_command == "prepare":
        anonymized_root = (
            Path(args.anonymized_root).resolve()
            if args.anonymized_root
            else default_anonymized_root(repo_root)
        )
        try:
            prepared = prepare_publication(repo_root, anonymized_root)
        except PublicationError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1
        print(f"Prepared beta snapshot commit: {prepared.sha}")
        print("Review this committed snapshot, then run:")
        print(f"  mapping-momentum publish check --sha {prepared.sha}")
        print(
            "Pushed beta is immediately public. Do not push until manual "
            "privacy review is complete."
        )
        return 0

    if args.publish_command == "check":
        try:
            from mm.report_checks import check_committed_snapshot

            result = check_committed_snapshot(repo_root, args.sha)
        except PublicationError as exc:
            try:
                sha = args.sha.lower()
                write_json(
                    candidate_check_path(repo_root, sha),
                    {
                        "success": False,
                        "sha": sha,
                        "error": str(exc),
                    },
                )
            except PublicationError:
                pass
            print(f"error: {exc}", file=sys.stderr)
            return 1
        print(f"Report checks passed for {result['sha']}.")
        print(
            "Inspect the screenshots and HTML in "
            f"{candidate_check_path(repo_root, result['sha']).parent}."
        )
        print(
            "Before approving, inspect visible content and embedded HTML data "
            "for identifiers, links, and sensitive content."
        )
        return 0

    if args.publish_command == "approve":
        try:
            check = read_successful_check(repo_root, args.sha)
            sha = check["sha"]
            if not _confirm_beta_publication(sha):
                print("Approval cancelled; no beta push was made.")
                return 0
            sha = approve_and_push_publication(
                repo_root,
                sha,
                affirmation=PRIVACY_AFFIRMATION,
            )
        except PublicationError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1
        print(f"Pushed reviewed beta commit: {sha}")
        print(
            "Verify the public beta ref before any stable promotion. "
            "beta does not have a public preview site."
        )
        return 0

    print("error: unknown publish command", file=sys.stderr)
    return 1


def _cmd_aggregate(args: argparse.Namespace) -> int:
    """Create an aggregate report from existing non-anonymized stats files."""
    from mm.outputs.aggregate import aggregate_reports, write_aggregate_report
    from mm.outputs.anonymize import anonymize_stats
    from mm.outputs.html_report import render_aggregate_report

    try:
        stats = aggregate_reports(args.reports, title=args.title)
        if args.anonymize:
            stats = anonymize_stats(stats)
        html = render_aggregate_report(stats)
        destination = write_aggregate_report(
            stats,
            html,
            Path(args.output_dir),
            args.report_id,
        )
    except (OSError, ValueError, KeyError) as exc:
        print(f"error: aggregate report failed: {exc}", file=sys.stderr)
        return 1

    print(f"Aggregate report written to {destination.parent}")
    return 0


def _cmd_capture(args: argparse.Namespace) -> int:
    """Capture raw map, changeset, and notes payloads for an offline fixture."""
    from mm.common.io import write_json
    from mm.config.loader import ConfigError, load_event_config
    from mm.pipeline import parse_window, skip_setup_changesets
    from mm.sources.workspace import (
        fetch_bbox,
        fetch_changeset_xml,
        fetch_changesets,
        fetch_notes,
        fetch_osm_xml,
    )

    try:
        config = load_event_config(Path(args.config))
    except (ConfigError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    activity = next(
        (item for item in config["activities"] if item["id"] == args.activity_id),
        None,
    )
    if activity is None:
        print(f"error: activity not found: {args.activity_id}", file=sys.stderr)
        return 1
    env = activity["environment"]

    start, end = parse_window(activity)
    workspace_id = activity["workspace_id"]
    if not isinstance(args.fixture_name, str) or not SLUG_PATTERN.fullmatch(
        args.fixture_name
    ):
        print(
            "error: fixture name must contain only lowercase letters, digits, "
            "and hyphens",
            file=sys.stderr,
        )
        return 1

    fixture_root = Path("tests/golden/fixtures").resolve()
    fixture_root.parent.mkdir(parents=True, exist_ok=True)
    fixture_dir = (fixture_root / args.fixture_name).resolve()
    if fixture_dir.parent != fixture_root:
        print("error: fixture path escapes the fixture directory", file=sys.stderr)
        return 1

    try:
        access_token = _get_access_token(env)
        with tempfile.TemporaryDirectory(dir=fixture_root.parent) as temp_name:
            staging_dir = Path(temp_name) / args.fixture_name
            staging_dir.mkdir()
            map_bytes = fetch_osm_xml(
                env,
                workspace_id,
                fetch_bbox(env, workspace_id, access_token),
                access_token,
            )
            (staging_dir / "map.osm").write_bytes(map_bytes)
            changesets = fetch_changesets(env, workspace_id, start, end, access_token)
            if not args.include_setup_changesets:
                changesets = skip_setup_changesets(changesets)
            write_json(staging_dir / "changesets.json", changesets)
            for item in changesets:
                if "id" in item:
                    (staging_dir / f"changeset-{item['id']}.osmchange").write_bytes(
                        fetch_changeset_xml(
                            env, workspace_id, int(item["id"]), access_token
                        )
                    )
            write_json(
                staging_dir / "notes.json",
                fetch_notes(env, workspace_id, access_token),
            )
            if fixture_dir.exists():
                shutil.rmtree(fixture_dir)
            fixture_dir.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(staging_dir), str(fixture_dir))
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"error: fixture capture failed: {exc}", file=sys.stderr)
        return 1

    print(f"Fixture captured to {fixture_dir}")
    return 0


def _render_from_stats(
    config: dict[str, Any],
    stats_path: Path,
    output_dir: Path,
    event_id: str,
    *,
    anonymize: bool = False,
    redact_note_content: bool = False,
) -> int:
    """Render index.html from an existing stats.json file.

    Reads the stats.json at *stats_path*, finds the matching activity config,
    and renders the HTML report to the standard output path.
    """
    from mm.common.io import read_json
    from mm.outputs.html_report import render_report, write_report
    from mm.outputs.json_stats import write_stats

    if not stats_path.exists():
        print(f"error: stats.json not found: {stats_path}", file=sys.stderr)
        return 1

    try:
        stats_value: object = read_json(stats_path)
    except Exception as exc:
        print(f"error: could not read {stats_path}: {exc}", file=sys.stderr)
        return 1
    if not isinstance(stats_value, dict):
        print(
            f"error: stats.json must contain a JSON object: {stats_path}",
            file=sys.stderr,
        )
        return 1
    stats: dict[str, Any] = cast(dict[str, Any], stats_value)
    if anonymize:
        from mm.outputs.anonymize import anonymize_stats

        stats = anonymize_stats(
            stats,
            redact_note_content=redact_note_content,
        )

    activity_id_value = stats.get("activity_id", "")
    if not isinstance(activity_id_value, str):
        print(
            "error: stats.json activity_id must be a string",
            file=sys.stderr,
        )
        return 1
    activity_id = activity_id_value
    # Find matching activity config
    activities: list[dict[str, Any]] = config.get("activities", [])
    activity = next(
        (a for a in activities if a.get("id") == activity_id),
        None,
    )
    if activity is None:
        # Fall back to first activity if activity_id doesn't match
        activity = activities[0] if activities else {}

    html = render_report(stats, config, activity)
    if anonymize:
        write_stats(stats, output_dir, event_id, activity_id or "activity")
    dest = write_report(html, output_dir, event_id, activity_id or "activity")
    print(f"Report written to {dest}")
    return 0


def _cmd_capture_quests(args: argparse.Namespace) -> int:
    """Handle the ``capture-quests`` subcommand.

    For each workspace activity in the event config that has a
    ``quest_definition_url``, fetches the upstream quest definition and
    writes it to ``<event-dir>/quest-definition.json``. Stamps the retrieval
    timestamp into ``event.json`` so cache freshness is recorded without a
    network round-trip.
    """
    from mm.config.loader import ConfigError, load_event_config
    from mm.quests.capture import capture_quest_definition, stamp_retrieval_date

    config_path = Path(args.config)
    if not config_path.exists():
        print(f"error: config path not found: {config_path}", file=sys.stderr)
        return 1

    try:
        config = load_event_config(config_path)
    except (ConfigError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    event_dir: Path = config["_event_dir"]
    event_json_path = event_dir / "event.json"
    activities = [
        activity
        for activity in config.get("activities", [])
        if activity.get("type") == "workspace" and activity.get("quest_definition_url")
    ]
    if not activities:
        print(
            "warning: no workspace activities with quest_definition_url found",
            file=sys.stderr,
        )
        return 0

    urls = {activity["quest_definition_url"] for activity in activities}
    if len(urls) > 1:
        print(
            "error: one event-level quest-definition.json can cache only one "
            "unique quest definition; split activities with different "
            "quest_definition_url values into separate event configs",
            file=sys.stderr,
        )
        return 1

    url = next(iter(urls))
    dest = event_dir / "quest-definition.json"
    print(f"fetching quest definition {url}")
    try:
        retrieval_date = capture_quest_definition(url, dest)
    except Exception as exc:
        print(f"error: failed to fetch quest definition: {exc}", file=sys.stderr)
        return 1

    for activity in activities:
        act_id: str = activity["id"]
        stamp_retrieval_date(event_json_path, act_id, retrieval_date)
        print(f"[{act_id}] using {dest} (retrieved {retrieval_date})")
    return 0
