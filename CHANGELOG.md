<!-- @format -->

# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/), and this project adheres to [Semantic Versioning](https://semver.org/) and [Conventional Commits](https://www.conventionalcommits.org/).

## [v1.15.0] - 2026-12-23

### Added

- Added 2025 and 2026 aggregates
- Added an optional `editors` setting to event configs (schema 1.3) to choose which editors' edits count; schemas 1.1 and 1.2 still work
- Added `utilities/build_report_fonts.py` to rebuild the fonts embedded in reports

### Changed

- Showed total questions answered on the landing page and in aggregate reports, which had counted changesets instead
- Counted only AVIV ScoutRoute edits in event reports, leaving out JOSM and Rapid
- Left workspace import and merge changesets out of reports, unless `--include-setup-changesets` is used
- Restyled reports and the landing page to the TDEI design system, with embedded fonts
- Opened event report maps with every marker in view
- Enlarged map popup photos, and made photo labels easier to read
- Linked report breadcrumbs to the landing page
- Changed notes on report maps from gray to teal, and labeled edits without a category "Uncategorized"

### Fixed

- Fixed larger events missing their oldest changesets, by reading past the API's 100-changeset limit
- Fixed missing notes, by raising the limit from 100 to 10,000 per workspace and including notes closed more than 7 days ago
- Fixed missing Panoramax photos, and added photos from notes and new features to picture galleries
- Fixed NDA Pierce County edits also counting under NDA Spanaway, by removing the duplicate event and limiting Spanaway to its event hours
- Fixed reports failing when a workspace's import exceeds 25 MB
- Retried dropped connections, timeouts, and temporary server errors, which had ended the whole report run
- Fixed note popups showing "No version data" instead of the note's text, date, and photos
- Fixed map popups being cut off by the edge of the map
- Scrolled to the map when a contributor's name is selected, and made names easier to tap
- Fit the aggregate contributor table to phone screens
- Fixed skipped heading levels for screen reader users

## [v1.14.0] - 2026-12-08

### Changed

- Moved aggregate outputs into their own `aggregates/` folder, alongside event reports

## [v1.13.0] - 2026-12-02

### Added

- Added a landing page with a map and links to reports

### Changed

- Scaled map icons by zoom to reduce overlap
- Prioritized map markers by OpenSidewalks entity type

## [v1.12.0] - 2026-11-30

### Changed

- Changed published report paths to `events/<event-id>/index.html` for single-activity reports and `aggregates/<aggregate-id>/index.html` for aggregates
- Replaced inferred event-series aggregates with explicit aggregate configs
- Moved event configs to schema 1.2, with explicit publication and note-redaction defaults
- Standardized activity IDs as `aviv-scoutroute`
- Moved publication and report-check files under `local-output/v<project-version>/`
- Moved cached quest definitions to `quest-definition.json` beside each event config

### Fixed

- Made the map legend keyboard-scrollable

## [v1.11.1] - 2026-11-29

### Fixed

- Fixed photo gallery accessible names and provider link touch targets

## [v1.11.0] - 2026-11-29

### Added

- Added an event setting to redact note content in anonymized reports

## [v1.10.0] - 2026-11-23

### Added

- Added Move Redmond event configs

## [v1.9.0] - 2026-11-20

### Added

- Added a gallery of geolocated photos beside the map
- Added a Mapping Momentum overview link to report headers

### Changed

- Moved the Contributors panel to the left column
- Removed the map height resize control
- Removed the redundant activity heading and count badges above the map

### Fixed

- Reduced excess space between the map and summary cards

## [v1.8.0] - 2026-11-19

### Added

- Added an "all" aggregate across configured events
- Added a one-command initial setup utility
- Added an agent skill for report development

### Changed

- Linked contributor rows to their map markers
- Replaced the Save / Export text controls with an Export button
- Expanded the map legend by default
- Made the map resize handle easier to see and grab
- Matched map navigation controls to the active theme
- Updated data and map provider attribution

### Fixed

- Separated map popup close buttons from scrollbars
- Kept long map popups on one continuous background
- Matched circle marker hover outlines to other map icons
- Extended summary card accent lines to the full card height

## [v1.7.0] - 2026-11-19

### Added

- Added a keyboard-accessible Save/Export control to download complete reports as HTML
- Added a GitHub Pages publishing process, with local tools to prepare, check, and approve beta snapshots before promoting them to stable
- Added a per-event `publish` setting to leave drafts out of report generation and public releases
- Added browser, accessibility, screenshot, and report-content checks for publication snapshots
- Added GitHub Actions workflows for source quality and stable promotion

### Changed

- Moved generated reports out of the source branch and into the Git-ignored `local-output/v<version>/`

## [v1.6.0] - 2026-11-16

### Added

- Added `utilities/generate_all.py` to regenerate all reports, quest answer logs, and aggregates, with a resume option for interrupted runs
- Added an Auto theme that follows the system setting
- Added shared navigation, breadcrumbs, summary cards, and a footer with the current version
- Added collapsible map legends and resizable maps
- Added category-specific map symbols
- Added Workspace contributor attribution alongside OpenStreetMap credit

### Changed

- Restyled reports with a responsive purple theme matching the Quest Definition Creator
- Recovered from Workspace server errors on large map requests by splitting the area
- Linked summary cards to their report sections, and moved the User Manual link to the TCAT Wiki
- Improved map symbol contrast, and set Fiord as the default basemap in dark mode

## [v1.5.0] - 2026-11-15

### Added

- Added map popups with per-version tag changes, contributor, and changeset details
- Added a link from the photo gallery to open the full-size image in a new tab

### Fixed

- Kept map icons aligned with the basemap during pan and zoom
- Made the photo gallery close with Escape
- Centered the photo gallery on screen

## [v1.4.0] - 2026-11-04

### Added

- Added `event --quest-answer-log` to export every answer to CSV, with its question, submitter, timestamp, changeset, and feature

## [v1.3.0] - 2026-10-26

### Added

- Added an `aggregate` command to combine event reports into one summary, counting each contributor once
- Added `--anonymize` (`-a`) to replace participant names with `Participant N` labels
- Added a light/dark theme toggle to reports
- Added a basemap selector with five OpenFreeMap styles
- Added optional environment variables for TDEI login
- Added anonymized reports and aggregates for all existing events
- Added anonymized offline sample reports

## [v1.2.0] - 2026-10-19

### Changed

- Switched Workspace authentication to interactive TDEI login prompts, so stored credentials are no longer required
- Split oversized map responses into smaller requests instead of failing
- Increased the Workspace request timeout to 120 seconds, and named the endpoint in timeout errors

## [v1.1.1] - 2026-10-19

### Added

- Added pictures, quotes, slideshows, and videos to reports
- Added minimal and maximal offline examples under `example/`, with generated reports

## [v1.0.0] - 2026-08-07

### Added

- Initial release

## [v0.1.0] - 2026-04-22

### Added

- Initial commit
