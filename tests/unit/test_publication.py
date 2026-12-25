"""Focused side-effect-free tests for local report publication."""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

import pytest

import mm.publication as publication
from mm.publication import (
    PRIVACY_AFFIRMATION,
    PublicationError,
    approve_and_push_publication,
)


def _completed(
    arguments: list[str],
    *,
    returncode: int = 0,
    stdout: str = "",
    stderr: str = "",
) -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess(
        arguments,
        returncode,
        stdout=stdout,
        stderr=stderr,
    )


def _candidate(repo: Path, sha: str, beta_parent_sha: str | None) -> None:
    project_file = repo / "pyproject.toml"
    if not project_file.exists():
        project_file.write_text(
            '[project]\nname = "test"\nversion = "1.2.3"\n',
            encoding="utf-8",
        )
    result_path = publication.candidate_check_path(repo, sha)
    result_path.parent.mkdir(parents=True, exist_ok=True)
    result_path.write_text(
        json.dumps({"success": True, "sha": sha}),
        encoding="utf-8",
    )
    candidate_path = (
        repo
        / "local-output"
        / f"v{publication.project_version(repo)}"
        / "publication-candidates"
        / sha
        / "candidate.json"
    )
    candidate_path.parent.mkdir(parents=True, exist_ok=True)
    candidate_path.write_text(
        json.dumps({"sha": sha, "beta_parent_sha": beta_parent_sha}),
        encoding="utf-8",
    )


def _ensure_project_version(repo: Path) -> None:
    project_file = repo / "pyproject.toml"
    if not project_file.exists():
        project_file.write_text(
            '[project]\nname = "test"\nversion = "1.2.3"\n',
            encoding="utf-8",
        )


def _event_config(repo: Path, event_id: str, *, publish: bool = True) -> None:
    path = repo / "configs" / "events" / event_id / "event.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            {
                "schema_version": "1.1",
                "type": "event",
                "id": event_id,
                "name": event_id,
                "date": event_id[:10],
                "publish": publish,
                "activities": [
                    {
                        "id": "aviv-scoutroute",
                        "type": "workspace",
                        "label": "AVIV ScoutRoute",
                        "project_group_id": ("aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"),
                        "workspace_id": 1,
                        "environment": "prod",
                        "quest_definition_url": "https://example.com/quest.json",
                        "time_window": {
                            "start": f"{event_id[:10]}T10:00:00Z",
                            "end": f"{event_id[:10]}T12:00:00Z",
                        },
                    }
                ],
            }
        ),
        encoding="utf-8",
    )


def _write_anonymized_report(
    anonymized_root: Path,
    relative_path: str,
    *,
    markers: list[dict[str, object]] | None = None,
    anonymized: bool = True,
    write_stats: bool = True,
) -> Path:
    report_path = anonymized_root / relative_path
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text("<html></html>\n", encoding="utf-8")
    if write_stats:
        stats_path = report_path.with_name("stats.json")
        stats_path.write_text(
            json.dumps(
                {
                    "anonymized": anonymized,
                    "markers": (
                        markers
                        if markers is not None
                        else [{"lat": 47.6, "lon": -122.3}]
                    ),
                }
            ),
            encoding="utf-8",
        )
    return report_path


def _configure_approval_fakes(
    monkeypatch: pytest.MonkeyPatch,
    *,
    repo_root: Path,
    candidate_sha: str,
    remote_beta: list[str | None],
    ancestor: bool = True,
) -> list[tuple[str, ...]]:
    calls: list[tuple[str, ...]] = []

    def fake_run_git(
        actual_repo: Path,
        arguments: list[str],
        *,
        check: bool = True,
    ) -> subprocess.CompletedProcess[str]:
        assert actual_repo.resolve() == repo_root.resolve()
        calls.append(tuple(arguments))
        if arguments and arguments[0] == "ls-remote":
            assert check
            assert arguments[-1] == "refs/heads/beta"
            remote_sha = remote_beta.pop(0)
            stdout = f"{remote_sha}\trefs/heads/beta\n" if remote_sha else ""
            return _completed(arguments, stdout=stdout)
        if arguments[:2] == ["rev-parse", "--verify"]:
            assert not check
            return _completed(arguments, stdout=f"{candidate_sha}\n")
        if arguments[:2] == ["cat-file", "-e"]:
            assert not check
            return _completed(arguments)
        if arguments[:2] == ["merge-base", "--is-ancestor"]:
            assert not check
            return _completed(arguments, returncode=0 if ancestor else 1)
        if arguments and arguments[0] == "fetch":
            assert not check
            return _completed(arguments)
        return _completed(arguments)

    monkeypatch.setattr(publication, "run_git", fake_run_git)
    return calls


def _configure_prepare_fakes(
    monkeypatch: pytest.MonkeyPatch,
    repo_root: Path,
    *,
    unexpected_file: str | None = None,
) -> list[tuple[str, set[str]]]:
    _ensure_project_version(repo_root)
    repo_root = repo_root.resolve()
    staged_snapshots: list[tuple[str, set[str]]] = []

    def fake_generate_golden_sample(
        actual_repo_root: Path,
        staging_dir: Path,
    ) -> None:
        assert actual_repo_root == repo_root
        golden_report = staging_dir / "golden-sample" / "index.html"
        golden_report.parent.mkdir(parents=True, exist_ok=True)
        golden_report.write_text("<html>sample</html>\n", encoding="utf-8")
        if unexpected_file is not None:
            unexpected = staging_dir / unexpected_file
            unexpected.parent.mkdir(parents=True, exist_ok=True)
            unexpected.write_text("unexpected\n", encoding="utf-8")

    def fake_run_git(
        working_tree: Path,
        arguments: list[str],
        *,
        check: bool = True,
    ) -> subprocess.CompletedProcess[str]:
        if arguments and arguments[0] == "ls-remote":
            assert working_tree == repo_root
            assert check
            return _completed(arguments)
        if arguments[:2] == ["worktree", "add"]:
            worktree = Path(arguments[3])
            worktree.mkdir(parents=True)
            (worktree / ".git").write_text("gitdir: metadata\n", encoding="utf-8")
            stale = worktree / "old" / "report.html"
            stale.parent.mkdir()
            stale.write_text("stale\n", encoding="utf-8")
        if arguments[:2] == ["add", "-A"]:
            assert (working_tree / ".git").is_file()
            assert not (working_tree / "old").exists()
            assert (working_tree / "index.html").is_file()
            staged_files = {
                path.relative_to(working_tree).as_posix()
                for path in working_tree.rglob("*")
                if path.is_file() and path.name != ".git"
            }
            staged_snapshots.append(
                (
                    (working_tree / "index.html").read_text(encoding="utf-8"),
                    staged_files,
                )
            )
        if arguments[:3] == ["diff", "--cached", "--quiet"]:
            assert not check
            return _completed(arguments, returncode=1)
        if arguments[:2] == ["rev-parse", "HEAD"]:
            return _completed(arguments, stdout=f"{'f' * 40}\n")
        if arguments[:2] == ["worktree", "remove"]:
            assert not check
        return _completed(arguments)

    monkeypatch.setattr(publication, "run_git", fake_run_git)
    monkeypatch.setattr(
        publication,
        "_generate_golden_sample",
        fake_generate_golden_sample,
    )
    return staged_snapshots


def test_approval_bootstraps_absent_beta_without_force(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An initial candidate may create beta, but the push remains non-forcing."""
    sha = "a" * 40
    _candidate(tmp_path, sha, None)
    calls = _configure_approval_fakes(
        monkeypatch,
        repo_root=tmp_path,
        candidate_sha=sha,
        remote_beta=[None, sha],
    )

    assert (
        approve_and_push_publication(
            tmp_path,
            sha,
            affirmation=PRIVACY_AFFIRMATION,
        )
        == sha
    )
    push = next(call for call in calls if call[0] == "push")
    assert all("--force" not in argument for argument in push)
    assert push[-1] == f"{sha}:refs/heads/beta"
    version_root = tmp_path / "local-output" / "v1.2.3"
    assert (version_root / "publication-candidates" / sha / "candidate.json").is_file()
    assert (version_root / "published" / f"{sha}.json").is_file()
    assert not (tmp_path / "local-storage").exists()


def test_approval_rejects_beta_that_advanced(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A non-ancestor beta tip requires a newly prepared candidate."""
    sha = "a" * 40
    parent = "b" * 40
    current = "c" * 40
    _candidate(tmp_path, sha, parent)
    _configure_approval_fakes(
        monkeypatch,
        repo_root=tmp_path,
        candidate_sha=sha,
        remote_beta=[current],
        ancestor=False,
    )

    with pytest.raises(PublicationError, match="advanced since preparation"):
        approve_and_push_publication(
            tmp_path,
            sha,
            affirmation=PRIVACY_AFFIRMATION,
        )


def test_approval_rejects_beta_appearing_after_parentless_prepare(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A branch race invalidates a candidate prepared for first publication."""
    sha = "a" * 40
    current = "b" * 40
    _candidate(tmp_path, sha, None)
    _configure_approval_fakes(
        monkeypatch,
        repo_root=tmp_path,
        candidate_sha=sha,
        remote_beta=[current],
    )

    with pytest.raises(PublicationError, match="appeared after preparation"):
        approve_and_push_publication(
            tmp_path,
            sha,
            affirmation=PRIVACY_AFFIRMATION,
        )


def test_prepare_publication_replaces_stale_worktree_files_but_keeps_git_metadata(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Preparing a snapshot replaces old reports without removing Git metadata."""
    event_id = "2026-01-01-cleanup"
    _event_config(tmp_path, event_id)
    anonymized_root = tmp_path / "anonymized"
    _write_anonymized_report(
        anonymized_root,
        f"events/{event_id}/aviv-scoutroute/index.html",
    )
    _configure_prepare_fakes(monkeypatch, tmp_path)

    prepared = publication.prepare_publication(tmp_path, anonymized_root)

    assert prepared.sha == "f" * 40


def test_prepare_publication_index_uses_explicit_aggregates_and_omits_golden_sample(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Include published reports and configured aggregates in the staged index."""
    event_ids = ["2026-01-01-nda-one", "2026-01-02-nda-two"]
    unincluded_series_ids = [
        "2026-01-03-hidden-one",
        "2026-01-04-hidden-two",
    ]
    for event_id in [*event_ids, *unincluded_series_ids]:
        _event_config(tmp_path, event_id)
    _event_config(tmp_path, "2026-01-05-draft-hidden", publish=False)
    anonymized_root = tmp_path / "anonymized"
    for event_id in [*event_ids, *unincluded_series_ids]:
        _write_anonymized_report(
            anonymized_root,
            f"events/{event_id}/aviv-scoutroute/index.html",
        )
    _write_anonymized_report(
        anonymized_root,
        "aggregates/nda/index.html",
    )
    _write_anonymized_report(
        anonymized_root,
        "aggregates/older/index.html",
    )
    _write_anonymized_report(
        anonymized_root,
        "aggregates/hidden/index.html",
    )
    aggregate_root = tmp_path / "configs" / "aggregates"
    aggregate_root.mkdir(parents=True)
    (aggregate_root / "nda.json").write_text(
        json.dumps(
            {
                "id": "nda",
                "title": "NDA Aggregate Contribution Report",
                "reports": [
                    {"event_id": event_id, "activity_id": "aviv-scoutroute"}
                    for event_id in event_ids
                ],
            }
        ),
        encoding="utf-8",
    )
    (aggregate_root / "older.json").write_text(
        json.dumps(
            {
                "id": "older",
                "title": "Older Aggregate Contribution Report",
                "reports": [
                    {
                        "event_id": "2026-01-01-nda-one",
                        "activity_id": "aviv-scoutroute",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    staged_snapshots = _configure_prepare_fakes(monkeypatch, tmp_path)

    prepared = publication.prepare_publication(tmp_path, anonymized_root)
    assert prepared.staging_directory is not None
    assert (prepared.staging_directory / "candidate.json").is_file()
    assert len(staged_snapshots) == 1
    index, staged_files = staged_snapshots[0]
    assert '<main id="main-content"' in index
    assert "Community mapping, made visible." in index
    assert 'class="landing-feature-grid"' in index
    assert re.search(
        r'<div class="landing-feature-grid">\s*'
        r'<section class="landing-hero".*?</section>\s*'
        r'<section id="sharing-model" class="landing-sharing section-card"'
        r".*?</section>\s*"
        r"</div>",
        index,
        re.DOTALL,
    )
    assert '<body class="landing-page">' in index
    assert "--mm-content-width: 1280px;" in index
    assert 'class="card landing-sharing-card"' in index
    assert "grid-template-columns: repeat(2, minmax(0, 1fr));" in index
    assert re.search(
        r"\.landing-feature-grid\s*\{[^}]*align-items: stretch;",
        index,
    )
    assert re.search(
        r"\.landing-report-layout\s*\{[^}]*align-items: stretch;",
        index,
    )
    assert re.search(r"\.landing-hero h1\s*\{\s*margin: 0;", index)
    assert re.search(
        r"\.landing-hero h1\s*\{[^}]*"
        r"font-size: clamp\(1\.75rem, 3vw, 2\.15rem\);",
        index,
    )
    assert not re.search(r"\.landing-hero h1\s*\{[^}]*max-width:", index)
    assert re.search(
        r"@media \(max-width: 1100px\)\s*\{\s*"
        r"\.landing-feature-grid\s*\{\s*"
        r"grid-template-columns: minmax\(0, 1fr\);",
        index,
    )
    assert "TDEI Workspaces / Public reports" not in index
    assert "A responsible reporting model" not in index
    assert "How reports are shared" not in index
    assert 'class="landing-visual"' not in index
    assert 'class="landing-stat-card"' not in index
    assert (
        'id="event-map-overview" class="section-card landing-section landing-map-card"'
    ) in index
    assert 'class="landing-report-layout"' in index
    assert (
        'id="public-reports" class="section-card landing-section landing-report-card"'
    ) in index
    assert "event-map-note" not in index
    assert "landing-map-note" not in index
    assert "landing-eyebrow" not in index
    assert re.search(
        r"\.landing-page \.skip-link\s*\{\s*position: absolute;",
        index,
    )
    assert ".landing-page .skip-link:not(:focus)" in index
    assert "clip-path: inset(50%);" in index
    assert ".skip-link:focus {" in index
    assert re.search(
        r"\.landing-feature-grid\s*\{[^}]*gap: 0\.9rem;",
        index,
    )
    assert re.search(
        r"\.landing-report-layout\s*\{[^}]*gap: 0\.9rem;"
        r"[^}]*margin-top: 0\.9rem;",
        index,
    )
    assert re.search(
        r"\.report-main\s*\{[^}]*padding: 1\.25rem 0\.75rem 1\.5rem;",
        index,
    )
    assert 'class="landing-report-scroll landing-report-scroll--events"' in index
    assert 'class="landing-report-scroll landing-report-scroll--aggregates"' in index
    assert 'aria-label="Event report list" tabindex="0"' in index
    assert 'aria-label="Aggregate report list" tabindex="0"' in index
    assert re.search(
        r"\.landing-report-scroll--events\s*\{\s*max-height: 22rem;",
        index,
    )
    assert re.search(
        r"\.landing-report-scroll--aggregates\s*\{\s*max-height: 12rem;",
        index,
    )
    assert "Full reports support internal analysis" in index
    assert "TCAT Wiki" in index
    assert 'data-theme-mode="dark"' in index
    assert '<footer class="report-footer" aria-label="Site footer">' in index
    assert "Taskar Center for Accessible Technology" in index
    assert "Mapping Momentum v1.2.3" in index
    event_group = re.search(
        r'<section class="landing-report-group" '
        r'aria-labelledby="event-heading">(.*?)</section>',
        index,
        re.DOTALL,
    )
    assert event_group is not None
    event_hrefs = re.findall(
        r'<a class="landing-report-link" href="([^"]+)"',
        event_group.group(1),
    )
    assert event_hrefs == [
        "events/2026-01-04-hidden-two/index.html",
        "events/2026-01-03-hidden-one/index.html",
        "events/2026-01-02-nda-two/index.html",
        "events/2026-01-01-nda-one/index.html",
    ]
    aggregate_group = re.search(
        r'<section class="landing-report-group" '
        r'aria-labelledby="aggregate-heading">(.*?)</section>',
        index,
        re.DOTALL,
    )
    assert aggregate_group is not None
    aggregate_hrefs = re.findall(
        r'<a class="landing-report-link" href="([^"]+)"',
        aggregate_group.group(1),
    )
    assert aggregate_hrefs == [
        "aggregates/nda/index.html",
        "aggregates/older/index.html",
    ]
    assert "Latest event" in aggregate_group.group(1)
    assert "Jan 2, 2026" in aggregate_group.group(1)
    assert "aggregates/nda/index.html" in index
    assert "NDA Aggregate Contribution Report" in index
    assert "Older Aggregate Contribution Report" in index
    assert "aggregates/hidden/index.html" not in index
    assert "2026-01-05-draft-hidden" not in index
    assert "2026-01-03-hidden-one" in index
    assert "2026-01-04-hidden-two" in index
    assert "event-map-data" in index
    assert "golden-sample" not in index
    assert "events/2026-01-01-nda-one/index.html" in staged_files
    assert "aggregates/nda/index.html" in staged_files
    assert "aggregates/older/index.html" in staged_files
    assert "golden-sample/index.html" in staged_files
    assert not any(path.endswith("stats.json") for path in staged_files)


def test_publication_index_embeds_coarse_medians_from_anonymized_stats(
    tmp_path: Path,
) -> None:
    """Embed only rounded report locations and links, never marker details."""
    event_id = "2026-01-01-map-point"
    _ensure_project_version(tmp_path)
    _event_config(tmp_path, event_id)
    config_path = tmp_path / "configs" / "events" / event_id / "event.json"
    config = json.loads(config_path.read_text(encoding="utf-8"))
    config["name"] = "SRTS: John Stanford Int'l"
    config["activities"][0]["label"] = "SRTS: John Stanford Int'l (1)"
    config_path.write_text(json.dumps(config), encoding="utf-8")
    anonymized_root = tmp_path / "anonymized"
    _write_anonymized_report(
        anonymized_root,
        f"events/{event_id}/aviv-scoutroute/index.html",
        markers=[
            {
                "lat": 47.6012,
                "lon": -122.3001,
                "contributor": "private-marker-detail",
            },
            {"lat": 47.6031, "lon": -122.3002},
            {"lat": 47.9, "lon": -122.8},
        ],
    )

    index = publication._publication_index(tmp_path, anonymized_root)
    match = re.search(
        r'<script id="event-map-data" type="application/json">'
        r"(.*?)</script>",
        index,
        re.DOTALL,
    )

    assert match is not None
    map_data = json.loads(match.group(1))
    assert map_data["type"] == "FeatureCollection"
    assert len(map_data["features"]) == 1
    feature = map_data["features"][0]
    assert feature["geometry"]["coordinates"] == [-122.3, 47.603]
    assert feature["properties"] == {
        "eventName": "SRTS: John Stanford Int'l",
        "activityName": "SRTS: John Stanford Int'l (1)",
        "label": "SRTS: John Stanford Int'l (1)",
        "href": f"events/{event_id}/index.html",
    }
    assert "private-marker-detail" not in index


def test_publication_index_shows_questions_answered(tmp_path: Path) -> None:
    """List each report's questions answered and the total across events."""
    event_id = "2026-01-01-answers"
    _ensure_project_version(tmp_path)
    _event_config(tmp_path, event_id)
    anonymized_root = tmp_path / "anonymized"
    relative = f"events/{event_id}/aviv-scoutroute/index.html"
    _write_anonymized_report(anonymized_root, relative)
    stats_path = (anonymized_root / relative).with_name("stats.json")
    stats = json.loads(stats_path.read_text(encoding="utf-8"))
    stats["changeset_count"] = 7
    stats["questions_answered"] = [{"category": "Curbs", "total": 1200}, {"total": 34}]
    stats_path.write_text(json.dumps(stats), encoding="utf-8")

    index = publication._publication_index(tmp_path, anonymized_root)

    assert (
        '<span class="landing-report-answers">1,234 questions answered</span>' in index
    )
    assert "1,234 questions answered / 1 events" in index


def test_publication_index_matches_report_map_presentation(
    tmp_path: Path,
) -> None:
    """Reuse report map styles, controls, and attribution on the landing page."""
    event_id = "2026-01-01-map-style"
    _ensure_project_version(tmp_path)
    _event_config(tmp_path, event_id)
    anonymized_root = tmp_path / "anonymized"
    _write_anonymized_report(
        anonymized_root,
        f"events/{event_id}/aviv-scoutroute/index.html",
    )

    index = publication._publication_index(tmp_path, anonymized_root)
    normalized_html = re.sub(r"\s+", " ", index)
    expected_attribution = (
        'Data: <a href="https://workspaces.sidewalks.washington.edu/" '
        'target="_blank" rel="noopener noreferrer">TDEI Workspaces</a> '
        "contributors | Map: "
        '<a href="https://openfreemap.org" target="_blank" '
        'rel="noopener noreferrer">OpenFreeMap</a> • '
        '<a href="https://www.openmaptiles.org/" target="_blank" '
        'rel="noopener noreferrer">© OpenMapTiles</a> • '
        '<a href="https://www.openstreetmap.org/copyright" target="_blank" '
        'rel="noopener noreferrer">© OpenStreetMap contributors</a>'
    )

    assert '<div class="map-wrapper">' in index
    assert 'class="section-card landing-section landing-map-card"' in index
    assert re.search(
        r"\.landing-map-card\s*\{[^}]*display:\s*flex;[^}]*"
        r"flex-direction:\s*column;",
        index,
    )
    assert re.search(
        r"\.landing-map-card\s+\.map-wrapper\s*\{[^}]*"
        r"flex:\s*1\s+1\s+auto;[^}]*max-height:\s*none;[^}]*"
        r"margin-bottom:\s*0;",
        index,
    )
    assert '<select id="map-style" aria-label="Basemap style">' in index
    assert expected_attribution in normalized_html
    assert ".sr-only {" in index
    assert ".map-wrapper .maplibregl-ctrl-group" in index
    assert "#map-style {" in index
    assert 'var preferredStyle = theme === "dark" ? "fiord" : "positron";' in index
    assert "root.dataset.theme === 'dark' ? 'fiord' : 'positron'" in index
    assert "new maplibregl.NavigationControl(), 'top-left'" in index
    assert "attributionControl: false" in index
    assert "Browse the report list beside the map." in index
    assert "MM_JINJA_EMBED_" not in index
    assert "report_theme_bootstrap.js" not in index
    assert "report_theme_controls.js" not in index
    for style in ("positron", "bright", "liberty", "dark", "fiord"):
        assert f'<option value="{style}"' in index


@pytest.mark.parametrize(
    ("anonymized", "write_stats"),
    [(False, True), (True, False)],
    ids=["full-stats", "missing-stats"],
)
def test_publication_index_requires_anonymized_stats(
    tmp_path: Path,
    anonymized: bool,
    write_stats: bool,
) -> None:
    """Do not generate public map data from missing or full report stats."""
    event_id = "2026-01-01-map-point"
    _event_config(tmp_path, event_id)
    anonymized_root = tmp_path / "anonymized"
    _write_anonymized_report(
        anonymized_root,
        f"events/{event_id}/aviv-scoutroute/index.html",
        anonymized=anonymized,
        write_stats=write_stats,
    )

    with pytest.raises(PublicationError, match="anonymized stats"):
        publication._publication_index(tmp_path, anonymized_root)


def test_publication_index_keeps_reports_without_mappable_markers(
    tmp_path: Path,
) -> None:
    """Keep reports listed when their anonymized stats contain no coordinates."""
    event_id = "2026-01-01-no-map-point"
    _ensure_project_version(tmp_path)
    _event_config(tmp_path, event_id)
    anonymized_root = tmp_path / "anonymized"
    _write_anonymized_report(
        anonymized_root,
        f"events/{event_id}/aviv-scoutroute/index.html",
        markers=[],
    )

    index = publication._publication_index(tmp_path, anonymized_root)

    assert 'id="event-map"' not in index
    assert "No published event reports have mappable locations yet." in index
    assert f"events/{event_id}/index.html" in index


@pytest.mark.parametrize("value", [None, 42])
def test_full_sha_rejects_non_string_values(value: object) -> None:
    """Reject malformed SHA inputs with the publication error contract."""
    with pytest.raises(PublicationError, match="full hexadecimal"):
        publication.full_sha(value)


@pytest.mark.parametrize("kind", ["missing", "symlink"])
def test_safe_staging_copy_rejects_unsafe_input(
    kind: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Publication rejects missing and symlinked report inputs."""
    _ensure_project_version(tmp_path)
    event_id = "2026-01-01-unsafe"
    _event_config(tmp_path, event_id)
    anonymized_root = tmp_path / "anonymized"
    source = anonymized_root / f"events/{event_id}/aviv-scoutroute/index.html"
    if kind == "symlink":
        _write_anonymized_report(
            anonymized_root,
            f"events/{event_id}/aviv-scoutroute/index.html",
        )
        original_is_symlink = Path.is_symlink

        def fake_is_symlink(path: Path) -> bool:
            return path == source or original_is_symlink(path)

        monkeypatch.setattr(
            Path,
            "is_symlink",
            fake_is_symlink,
        )

    with pytest.raises(PublicationError, match=kind):
        publication.prepare_publication(tmp_path, anonymized_root)


def test_prepare_publication_rejects_destination_escape(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A malformed allowlist destination cannot escape the staging root."""
    _ensure_project_version(tmp_path)
    source = tmp_path / "source.html"
    source.write_text("<html></html>\n", encoding="utf-8")
    anonymized_root = tmp_path / "anonymized"

    def unsafe_allowlist(
        repo_root: Path,
        expected_anonymized_root: Path,
    ) -> tuple[list[tuple[Path, str]], list[str]]:
        assert repo_root == tmp_path.resolve()
        assert expected_anonymized_root == anonymized_root.resolve()
        return [(source, "../escape.html")], [
            "index.html",
            "golden-sample/index.html",
            ".nojekyll",
        ]

    monkeypatch.setattr(publication, "publication_allowlist", unsafe_allowlist)

    with pytest.raises(PublicationError, match="escapes staging"):
        publication.prepare_publication(tmp_path, anonymized_root)


def test_prepare_publication_rejects_unexpected_staged_file(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Unexpected files generated during preparation block the snapshot."""
    _ensure_project_version(tmp_path)
    event_id = "2026-01-01-unexpected"
    _event_config(tmp_path, event_id)
    anonymized_root = tmp_path / "anonymized"
    _write_anonymized_report(
        anonymized_root,
        f"events/{event_id}/aviv-scoutroute/index.html",
    )
    _configure_prepare_fakes(
        monkeypatch,
        tmp_path,
        unexpected_file="unexpected.json",
    )

    with pytest.raises(PublicationError, match=r"unexpected: unexpected\.json"):
        publication.prepare_publication(tmp_path, anonymized_root)


def test_approval_requires_exact_privacy_affirmation(tmp_path: Path) -> None:
    """Programmatic publication callers must provide the exact review statement."""
    with pytest.raises(PublicationError, match="exact privacy affirmation"):
        approve_and_push_publication(
            tmp_path,
            "a" * 40,
            affirmation="Yes",
        )
