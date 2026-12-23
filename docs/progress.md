# Skill Warden Progress

Read this first when returning to the repository. Architecture is in `docs/architecture.md`, the reconciled roadmap is in `docs/milestones.md`, and rationale is in `docs/decisions/`.

## Status Legend

- **Completed and verified**: Acceptance criteria met and verified by running tests/commands.
- **Implemented with verification pending**: Code written; verification not yet complete.
- **Partially implemented**: Some tasks complete.
- **Superseded**: Replaced by revised roadmap (`docs/decisions/0016-pivot-to-skill-change-review.md`).
- **Deferred**: Explicitly out of scope for the initial developer preview.
- **Blocked**: Waiting on an external dependency (for example, external developer participation).

## Re-entry Note

- **2026-12-23 (M6):**
  - **Stopped:** Completed M6.1–M6.5 on branch `cursor/product-architecture-migration-2c2c`. Disabled placeholder `true` detonation (`detonation_unavailable`, cannot be overridden by approvals), wired `doctor --docker` to report detonation unavailable, separated stage completion from findings in `StageResult`/`RunOutcome`/`policy.py`, wired all supported config options in `cli.py`/`pipeline.py`, stabilized Semgrep rule IDs and package-relative paths with `--disable-nosem` and `--no-git-ignore`, and reconciled docs/ADRs. Verified 100% branch & mutation coverage on `policy.py` and ≥90% mutation kill rate on `static/semgrep.py`.
  - **Next:** Implement M7 (immutable package snapshots, evidence, capabilities, and instruction-to-file references).

## Baseline Verification (2026-12-23)

Independently verified `main` at `c81c60f` before migration:
- `.venv/bin/python -m pytest -q`: `534 passed, 26 deselected in 332.64s`
- `.venv/bin/python scripts/ci.py lint`: passed
- `.venv/bin/python scripts/ci.py types`: `Success: no issues found in 22 source files`
- `.venv/bin/python scripts/ci.py imports`: `Contracts: 3 kept, 0 broken`

## Milestone Tracker

### Historical Milestones (Preserved)

| Milestone | Status | Notes |
| --- | --- | --- |
| M0 Hackathon baseline | Completed and verified | Historical baseline (`8a0f168`), ClickHouse removed in M2-14 |
| M1 Walking skeleton | Completed and verified | CLI, packaging smoke test, SQLite history |
| M2 Fail-closed core | Completed and verified | Intake, hash v2, dual frontmatter, Semgrep, pure policy, coverage/mutation gates |
| M3 Detection quality | Completed and verified | 8 Semgrep rule packs, metamorphic harness, benign ratchet (9 skills) |
| M4 Bring your own model | Completed and verified | Optional tool-free LLM reader, strict config, `init`, `doctor` |
| M5 Living with false positives | Completed and verified | Exact-hash `approvals.toml`, hash-chained SQLite history |
| Old M6–M10 (Docker detonation, honeytokens, sink, agent phase, evasion profiles) | Superseded / Deferred | Replaced by revised M6–M14 (`docs/decisions/0016-pivot-to-skill-change-review.md`) |

### Revised Roadmap (Engineering Readiness vs Empirical Validation)

| Milestone | Category | Status | Notes |
| --- | --- | --- | --- |
| **M6** Restore correctness & migrate architecture | Engineering | **Completed and verified** | M6.1–M6.5 done; `policy.py` 100% mutants killed, `static/semgrep.py` ≥90% |
| **M7** Package snapshots & evidence infrastructure | Engineering | Not started | Next |
| **M8** Version comparison engine | Engineering | Not started | `skill-warden diff` |
| **M9** Security-relevant instruction change analysis | Engineering | Not started | Git push, publish, delete safeguards + optional LLM |
| **M10** Git repository & pull request integration | Engineering | Not started | `skill-warden review` + GitHub Actions example |
| **M11** Evaluation & competitive benchmarking | Engineering / Empirical | Not started | Manifest, benign corpus, harness, benchmark results |
| **M12** Developer preview & open-source readiness | Engineering | Not started | README, security/threat docs, packaging, demo |
| **M13** External developer validation | Empirical product validation | Blocked (external participants) | Protocol & worksheet to be prepared; requires real external developers |
| **M14** Security regression checks | Engineering | Not started | Typed static review expectations |
