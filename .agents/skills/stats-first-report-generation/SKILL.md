---
name: stats-first-report-generation
description: Generate a new version of all Mapping Momentum event and aggregate reports from existing full stats, refreshing Workspace data only for new or updated event configs.
---

<!-- @format -->

# Stats-First Report Generation

Use this workflow when asked to generate all reports for the current project version, especially when a prior `local-output/v<version>/full` contains the source stats. Reuse stats by default; do not rerun the configured event suite against Workspaces.

## Rules

- Run terminal commands only after activating the project environment with `\.venv\Scripts\Activate.ps1`.
- Choose the prior full-output version that contains the newest suitable stats and record it explicitly; do not assume the current version has stats or blindly pick a version folder.
- Copy the prior full-output tree to the current version's `full` directory before rendering. The full stats contain contributor identities; keep them local and never paste their contents into chat.
- Identify new or updated event configs relative to the stats being reused. Compare the current configs with the relevant version-control revision or saved config snapshot for the source stats; stats files do not capture every config field. If the baseline is unknown, do not claim configs are unchanged or make live requests by assumption—ask for the baseline or report the uncertainty. Make normal authenticated Workspace requests only for event configs known to be new or updated, never for the whole suite just because the project version changed.
- If an unchanged event has no reusable full stats in the chosen source version, check other prior full-output versions. If no source stats exist, stop and report the missing event rather than fetching Workspace data for an unchanged config.
- Render every published event from its full stats into both full and anonymized output. Rebuild every configured aggregate from the current full event stats, then generate its anonymized counterpart. Do not aggregate anonymized event stats; contributor identities need to be reconciled first.
- Keep generated files under ignored `local-output/v<project-version>/`. Do not prepare, push, or promote a publication snapshot unless explicitly requested.
- Do not use `utilities/generate_all.py` for this workflow: it fetches live event data and regenerates the entire suite.
- This is a data-generation workflow, not an interactive design review. Do not take screenshots unless the user also asks for a visual review.
- If visual review is requested, use Device Emulation with a 1440 × 900 CSS-pixel viewport as the default desktop target, then check responsive breakpoints relevant to the change.

## Workflow

### 1. Inspect the version and source files

Activate the environment before running commands. Read the current project version from `pyproject.toml`, then choose a prior full-output directory with the desired source stats. Enumerate published event configs and aggregate configs, excluding templates and configs with `publish: false`. Check that every activity used by those configs has a `stats.json` in the source tree, and verify config changes against a known version-control revision or saved config snapshot from the source stats generation. Stats alone cannot prove that event config fields such as the title, label, or privacy settings match the current config. If older stats have no config baseline, compare configs to a known Git commit; without one, pause and ask before treating events as unchanged or making live requests.

If a config is new or updated, fetch fresh stats only for that config, using the normal event command and `--quest-answer-log`; run each affected event once. Do not refresh unchanged configs. If a required config baseline or unchanged event's source stats cannot be established, stop and report the specific uncertainty or missing files before making any live request.

### 2. Copy the source full-output tree

```powershell
.\.venv\Scripts\Activate.ps1
$Version = python -c "import tomllib; from pathlib import Path; print(tomllib.loads(Path('pyproject.toml').read_text(encoding='utf-8'))['project']['version'])"
$SourceVersion = "1.11.1" # Set to the inspected prior version.
$SourceFullRoot = "local-output\v$SourceVersion\full"
$FullRoot = "local-output\v$Version\full"
$AnonymizedRoot = "local-output\v$Version\anonymized"
if (-not (Test-Path $SourceFullRoot)) { throw "Missing source full-output tree: $SourceFullRoot" }
New-Item -ItemType Directory -Path $FullRoot -Force | Out-Null
Copy-Item -Path "$SourceFullRoot\*" -Destination $FullRoot -Recurse -Force
```

Run any required one-config live refreshes after copying, targeting `$FullRoot` so refreshed stats replace the copied versions:

```powershell
mapping-momentum event --config "configs\events\<event-id>\event.json" --output-dir $FullRoot --quest-answer-log
if ($LASTEXITCODE -ne 0) { throw "Event generation failed for <event-id>" }
```

### 3. Render event reports from full stats

```powershell
$EventConfigs = Get-ChildItem configs\events -Recurse -Filter event.json | Sort-Object FullName
foreach ($ConfigFile in $EventConfigs) {
    if ($ConfigFile.DirectoryName -match '(^|[\\/])template([\\/]|$)') { continue }
    $Config = Get-Content $ConfigFile.FullName -Raw | ConvertFrom-Json
    if ($Config.publish -eq $false) { continue }
    foreach ($Activity in $Config.activities) {
        $StatsPath = Join-Path $FullRoot ("events\{0}\{1}\stats.json" -f $Config.id, $Activity.id)
        if (-not (Test-Path $StatsPath)) { throw "Missing full stats: $StatsPath" }
        mapping-momentum event --config $ConfigFile.FullName --render-from-stats $StatsPath --output-dir $FullRoot
        if ($LASTEXITCODE -ne 0) { throw "Full report render failed for $($Config.id)/$($Activity.id)" }
        mapping-momentum event --config $ConfigFile.FullName --render-from-stats $StatsPath --output-dir $AnonymizedRoot --anonymize
        if ($LASTEXITCODE -ne 0) { throw "Anonymized report render failed for $($Config.id)/$($Activity.id)" }
    }
}
```

### 4. Rebuild configured aggregates

Use each `configs/aggregates/*.json` definition. Resolve every report path under `$FullRoot`, then run the aggregate command once for full output and once with `--anonymize`. Pass `--output-dir "$FullRoot\events"` (and the matching anonymized path); the aggregate writer adds `aggregates/<id>` beneath that directory.

```powershell
$AggregateConfigs = Get-ChildItem configs\aggregates -Filter *.json | Sort-Object Name
foreach ($AggregateFile in $AggregateConfigs) {
    $Aggregate = Get-Content $AggregateFile.FullName -Raw | ConvertFrom-Json
    $StatsPaths = @($Aggregate.reports | ForEach-Object {
        Join-Path $FullRoot ("events\{0}\{1}\stats.json" -f $_.event_id, $_.activity_id)
    })
    foreach ($StatsPath in $StatsPaths) {
        if (-not (Test-Path $StatsPath)) { throw "Missing aggregate source stats: $StatsPath" }
    }
    mapping-momentum aggregate --reports $StatsPaths --report-id $Aggregate.id --title $Aggregate.title --output-dir "$FullRoot\events"
    if ($LASTEXITCODE -ne 0) { throw "Full aggregate failed for $($Aggregate.id)" }
    mapping-momentum aggregate --reports $StatsPaths --report-id $Aggregate.id --title $Aggregate.title --output-dir "$AnonymizedRoot\events" --anonymize
    if ($LASTEXITCODE -ne 0) { throw "Anonymized aggregate failed for $($Aggregate.id)" }
}
```

## Verify and report

- Confirm each published event activity has `index.html` under both `local-output/v<version>/full/events/...` and `local-output/v<version>/anonymized/events/...`.
- Confirm every configured aggregate has `index.html` under both `.../full/events/aggregates/<id>/` and `.../anonymized/events/aggregates/<id>/`.
- Report the source version, current output paths, number of event reports and aggregates generated, which configs required live refreshes (if any), and any validation limitations. State explicitly when no live Workspace requests were made.
- Do not run tests for generation-only work. For code changes to rendering or aggregation, use the focused existing tests and add only behavior-specific assertions.
