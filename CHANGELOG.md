# Changelog

All notable changes to `vertical-video-qa` are documented in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and [Semantic Versioning](https://semver.org/).

## [0.2.0] - 2026-12-14

### Added
- Reusable composite GitHub Action (`action.yml`) with automatic FFmpeg setup and `$GITHUB_STEP_SUMMARY` Markdown report.
- Batch directory auditing (`vertical-video-qa ./renders/`).
- EBU R128 integrated loudness (LUFS) and true peak (dBTP) checks via FFmpeg `loudnorm`.
- 6-frame visual contact sheet PNG generator (`--contact-sheet-dir`).

## [0.1.0] - 2026-12-14

### Added
- Initial Python CLI (`vertical-video-qa`) for 9:16 vertical video validation.
- Resolution (`1080x1920`), `SAR 1:1`, `DAR 9:16`, FPS, dead-silence (`>= 0.25s`), and black-bar letterboxing checks.
- JSON and Markdown report exporters.
