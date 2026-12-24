# Open-source readiness workstream

This document tracks the independent OSS-01 through OSS-09 sprint. It does not replace, renumber, or complete the architectural milestones in `docs/milestones.md`. Existing milestone acceptance criteria remain authoritative.

The target is engineering readiness for an eventual public preview: a repository that external developers can install, understand, use, and contribute to. Completion does not mean the product architecture is finished, that benchmark targets have been met, or that the project is ready to make security claims.

## Status legend

- **In progress**: work started
- **Completed**: acceptance criteria met and verified
- **Blocked**: waiting on a maintainer decision or external dependency
- **Deferred**: recorded, not implemented in this sprint

## Baseline (2026-12-23, `main` at `028ead9`)

Recorded before cleanup:

| Check | Result |
| --- | --- |
| `python scripts/ci.py lint` | passed |
| `python scripts/ci.py types` | `Success: no issues found in 33 source files` |
| `python scripts/ci.py imports` | `Contracts: 3 kept, 0 broken` |
| `python -m pytest -q` | `582 passed, 26 deselected in 352.73s` |

## Task tracker

| ID | Task | Status | Notes |
| --- | --- | --- | --- |
| OSS-01 | Repository audit and cleanup | Completed | Inventory in `docs/repository-inventory.md`; leftover root `docker/` and ClickHouse editor setting removed |
| OSS-02 | Engineering standards and code quality | Completed | `AGENTS.md` added; stale detonation comments corrected |
| OSS-03 | Packaging and installation | Completed | Wheel and sdist built; isolated installs verified. Name recommendation: `agent-skill-warden` |
| OSS-04 | Developer experience and CLI polish | Completed | Help text, `--version`, doctor diagnostics, error messages |
| OSS-05 | Open-source infrastructure | Completed | MIT `LICENSE` prepared for maintainer review; `NOTICE` records fixture licenses |
| OSS-06 | Professional documentation with Mintlify | Completed | `mint validate` and `mint broken-links` passed; local preview rendered |
| OSS-07 | Examples and onboarding | Completed | Four demonstration cases plus the existing safeguard-waiver demo |
| OSS-08 | CI and release preparation | Completed | Packaging and docs jobs added; release steps in `docs/release.md` |
| OSS-09 | Final integration and quality review | Completed | Handoff in `docs/open-source-handoff.md` |

## Integration order

1. Repository cleanup and engineering quality
2. Packaging and CLI developer experience
3. Open-source infrastructure and documentation
4. Examples, CI and release preparation

Later PRs depend on earlier ones. Merge in that order.

## Maintainer decisions required

These items are recorded so independent work can continue. None of them block local engineering readiness.

1. **PyPI distribution name.** `skill-warden` is already published by W3OSC (`https://pypi.org/project/skill-warden/`, latest 1.0.1). This repository must not publish under that name. Import namespace `skill_warden` and CLI command `skill-warden` should stay unless the maintainer decides otherwise. See the packaging notes added in OSS-03.
2. **License copyright holder.** A standard MIT `LICENSE` is prepared for review. Confirm the copyright line before a public release.
3. **Repository name.** The GitHub remote is still `Manav1712/tokensand-hack`. This sprint does not rename it.
4. **Public contact for security reports.** `SECURITY.md` uses GitHub Security Advisories. No private email is invented.
5. **Mintlify / PyPI / docs hosting accounts.** Prepare only. Do not create accounts, publish packages, or deploy docs.
6. **Whether to keep the historical `demo/` React visualization** in the public tree. It is retained and documented as a deferred hackathon artifact.

## Out of scope (unchanged)

Existing incomplete architectural milestones, benchmark design, historical dataset construction, competitor evaluations, quantitative detection claims, user studies, new detection rules, runtime monitoring, agent sandboxing, hosted services, major product expansion, and public release.
