<!-- @format -->

# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/), and this project adheres to [Semantic Versioning](https://semver.org/) and [Conventional Commits](https://www.conventionalcommits.org/).

## [v1.15.0] - 2026-12-23

### Changed

- Showed total questions answered on the landing page and in aggregate reports, which had counted changesets as "quest answers"
- Opened event report maps with every marker in view
- Counted only AVIV ScoutRoute edits in event reports, leaving out JOSM and Rapid
- Left workspace import and merge changesets out of reports by default; `--include-setup-changesets` includes them
- Restyled reports and the landing page to the TDEI design system; category icon colors on report maps are unchanged
- Matched the uncategorized icon color on aggregate report maps to event reports, and labeled edits without a category "Uncategorized" throughout
- Changed notes on report maps from gray to teal, so they stand out from uncategorized items, and the "create" popup tag from teal to blue
- Made the item type and photo source link easier to read on picture gallery and map popup photos, and enlarged the popup photos
- Removed redundant activity labels, linked report breadcrumbs to the library, prioritized summary metrics, and standardized bar corners
- Embedded trimmed fonts in each report
- Expanded the landing-page map to fill its report card while retaining matching padding

### Added

- Added per-year aggregates for 2025 and 2026, grouped by event date
- Added event config schema 1.3 with an optional `editors` setting to allow or disallow editors by name, with `AVIV ScoutRoute` covering every name the app records; the event template allows AVIV ScoutRoute, Rapid, and JOSM; 1.1 and 1.2 configs still work
- Added `utilities/build_report_fonts.py` to rebuild the embedded fonts, with `fonttools` as a dev dependency

### Fixed

- Fixed Panoramax photos missing from picture galleries, map popups, and photo counts, and added photos linked from notes and new features to galleries
- Paged Workspaces changeset queries past the API's 100-changeset limit, which had dropped the oldest changesets from larger events
- Fixed reports failing when a workspace's import exceeds the 25 MB download limit
- Retried dropped connections, timeouts, and temporary server errors, which had ended the whole report run
- Made contributor names scroll the page to the map when selected, and made them easier to tap
- Fixed map popups being cut off by the edge of the map in event reports
- Fixed note popups saying "No version data" instead of showing the note's text, date, and photos
- Fixed contributor bars being hard to see in dark mode, and answer-choice bars in light mode
- Fixed skipped heading levels in event reports for screen reader users
- Fit the aggregate contributor table to phone screens
- Raised the note limit from 100 to 10,000 per workspace, and included notes closed more than 7 days ago
- Removed the deleted Pierce County event from the all-events aggregate

## [v1.14.0] - 2026-12-08

### Changed

- Separated aggregate outputs into a version-root `aggregates/` directory alongside event reports.

## [v1.13.0] - 2026-12-02

### Added

- Added a main landing page with a map and links to reports

### Changed

- Prioritized map markers by OpenSidewalks entity type
- Scaled icons by zoom to reduce overlap
- Updated agent skills to specify default page size targets

## [v1.12.0] - 2026-11-30

### Changed

- Replaced inferred event-series aggregates with explicit aggregate configs and publication links.
- Updated published routes to `events/<event-id>/index.html` for single-activity reports and `aggregates/<aggregate-id>/index.html` for aggregates.
- Standardized activity IDs as `aviv-scoutroute` across event configs, aggregate definitions, tests, and examples.
- Migrated event configs and examples to schema 1.2 with explicit publication and note-redaction defaults.
- Moved all publication and report-check artifacts under `local-output/v<project-version>/`.
- Flattened cached Workspace quest definitions to `quest-definition.json` beside each event config.

### Fixed

- Made the map legend keyboard-scrollable in event and aggregate reports.

## [v1.11.1] - 2026-11-29

### Fixed

- Fixed photo-gallery accessible names and provider-link touch targets.

## [v1.11.0] - 2026-11-29

### Added

- Added event-level note-content redaction for anonymized reports.

## [v1.10.0] - 2026-11-23

### Added

- Added Move Redmond event configs.

## [v1.9.0] - 2026-11-20

### Added

- Added a map-side gallery for geolocated photos.
- Added a linked Mapping Momentum overview to report headers.

### Changed

- Moved the Contributors panel to the left column.
- Removed the redundant activity heading and count badges above the map.
- Removed the map height resize control.

### Fixed

- Reduced excess vertical space between the activity map and summary cards.

## [v1.8.0] - 2026-11-19

### Added

- Added an "all" aggregate across configured events.
- Added a one-command initial setup utility.
- Added an agent skill for iterating on report development.

### Changed

- Linked contributor rows to matching map markers.
- Replaced Save / Export text controls with a theme-matched Export button.
- Matched map navigation controls to the active theme.
- Updated data and map-provider attribution.
- Renamed "Map legend" to "Map Legend" and expanded it by default.
- Made the map resize handle easier to see and grab.

### Fixed

- Inset map popup close buttons and separated them from scrollbars.
- Kept long map popups within a continuous background surface.
- Matched circle marker hover outlines to other map icons.
- Extended metric-card accent lines to the full card height.

## [v1.7.0] - 2026-11-19

### Added

- Introduced a reviewed publication path for a GitHub Pages site, with local tooling to prepare, check, and approve beta snapshots before promoting the exact reviewed snapshot to stable.
- Added source-quality and stable-promotion GitHub Actions workflows.
- Added local Playwright, axe-core, screenshot, and report-contract checks for publication snapshots.
- Added a per-event `publish` setting to exclude drafts from report generation and public releases.
- Added a keyboard-accessible Save/Export control that downloads complete activity and aggregate HTML reports.

### Changed

- Removed tracked generated real-event and aggregate output from the source branch.
- Moved generated anonymized reports and synthetic publication inputs to ignored local-output directories.
- Grouped generated full and anonymized reports under the shared versioned `local-output/v<version>/` directory.

## [v1.6.0] - 2026-11-16

### Added

- Added system-following Auto theme selection to standalone reports.
- Added shared report navigation, breadcrumbs, summary cards, and a branded footer with the current version.
- Added collapsible map legends and vertically resizable map panes.
- Added category-specific map symbols and Workspace contributor attribution alongside OpenStreetMap credit.
- Added `utilities/generate_all.py` to discover configured events and regenerate versioned full reports, quest-answer logs, anonymized copies, and aggregates, with a resume option for interrupted runs.

### Changed

- Reworked activity and aggregate report layouts to follow the Quest Definition Creator's responsive purple theme and panel styling.
- Linked summary cards to relevant report sections and moved the User Manual link to the TCAT Wiki.
- Improved map symbol edges and contrast, and set Fiord as the default basemap in dark mode.
- Extended bounded map subdivision to recover from Workspace server errors on large map requests.
- Re-rendered published event reports, aggregates, and offline examples with the refreshed UI.

## [v1.5.0] - 2026-11-15

### Added

- Added interactive map-element details with per-version tag diffs and contributor and changeset metadata.
- Added a generic link from the photo gallery to open the full-size image in a new tab.
- Regenerated anonymized output reports with new features implemented.

### Fixed

- Kept interactive map icons aligned with the basemap during pan and zoom by rendering them in MapLibre layers.
- Centered the photo gallery popup in the viewport.
- Made the photo gallery dismissible with Escape.
- Fixed contributor and tag-diff map popups closing immediately after marker clicks.

## [v1.4.0] - 2026-11-04

### Added

- Added opt-in `event --quest-answer-log` CSV export with per-answer question, answer, submitter, timestamp, changeset, and feature metadata.

## [v1.3.0] - 2026-10-26

### Added

- Added `--anonymize` (`-a`) parameter to replace structured participant names with stable `Participant N` labels in report data, map histories, and quote attributions.
- Added anonymized minimal and maximal offline sample reports.
- Added optional environment-variable credentials for programmatic TDEI authentication while retaining secure interactive prompts.
- Added a viewer basemap selector for OpenFreeMap's Positron (default), Bright, Liberty, Dark, and Fiord styles.
- Added a persistent, accessible light/dark theme toggle to HTML reports, with TCAT Wiki purple/gold accents and automatic Fiord basemaps in dark mode.
- Added an `aggregate` command to merge non-anonymized per-event reports, deduplicate contributors by username, and produce a cross-event HTML summary.
- Added anonymized outputs and aggregates for all existing event configs.

### Changed

- Applied standardized formatting and updated event configs.

## [v1.2.0] - 2026-10-19

### Changed

- Updated Workspace authentication to use interactive TDEI login prompts and send the short-lived access token using the workspace-ID Basic auth format. The CLI no longer requires persistent credential environment variables.
- Increased the Workspace API data-request timeout to 120 seconds for large workspaces and added endpoint context to timeout errors.
- Automatically subdivided oversized map responses into smaller Workspace requests instead of failing at the per-response byte limit.

## [v1.1.1] - 2026-10-19

### Added

- Added report support for local picture files/directories, quote lists with optional attribution, slideshow image URLs, and hosted or direct video URLs.
- Embedded local report pictures into generated stats and rendered the new content sections in HTML reports.
- Added complete synthetic minimal and maximal offline runs under `example/`, including raw Workspace payloads, quest caches, SVG assets, and an end-to-end runner.
- Included generated `stats.json` and `index.html` artifacts for both offline examples, with links and regeneration commands in `example/README.md`.

### Fixed

- Corrected Python exception tuple syntax in Workspace parsing and time filtering so the full test suite runs on Python 3.
- Made nested `report` media settings override event-level settings and scoped offline example credentials to config validation.
- Fixed changelog content and formatting.

## [v1.0.0] - 2026-08-07

### Added

- Initial release

## [v0.1.0] - 2026-04-22

### Added

- Initial commit
