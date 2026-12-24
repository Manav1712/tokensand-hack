# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Added

- Open-source readiness tracker, repository inventory, and contributor notes.
- CLI `--help` descriptions and `--version`.
- Packaging metadata and local wheel/sdist validation notes.
- Demonstration examples for ordinary, strengthened, weakened, and companion-file updates.
- Release preparation notes in `docs/release.md`.
- Packaging and documentation checks in the PR workflow.

### Changed

- Removed leftover root Docker contexts that had been superseded by packaged contexts.
- README installation notes now warn that PyPI `skill-warden` is an unrelated project.

### Security

- Supported commands still treat skill contents as untrusted data and fail closed on deferred detonation.

## [0.1.0] - 2026-12-23

Developer preview of skill change review: `scan`, `diff`, `review`, approvals, and local history.
