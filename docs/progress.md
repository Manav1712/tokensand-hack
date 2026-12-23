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

- **2026-12-23 (M6–M14 Developer Preview):**
  - **Stopped:** Completed the engineering migration across M6–M10, M11 (manifest & automated harness), M12 (developer preview docs, packaging, demo), M13 (pilot protocol & reviewer worksheet prepared; empirical validation remains blocked on external participants), and M14 (typed static review expectations) on branch `cursor/product-architecture-migration-2c2c`.
  - **Next:** Expand real-world licensed historical dataset & benign corpus, run pinned competitor benchmarks, finalize public PyPI distribution name, and execute M13 external developer pilot after maintainer outreach authorization.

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
| **M7** Package snapshots & evidence infrastructure | Engineering | **Completed and verified** | `snapshot.py`, `evidence.py`, `capabilities.py`, `references.py` |
| **M8** Version comparison engine | Engineering | **Completed and verified** | Pure `comparison.py` + `analyzer.py`, line-shift-tolerant diffs, approval invalidation |
| **M9** Security-relevant instruction change analysis | Engineering | **Completed and verified** | `instructions.py` (git push, publish, delete, safeguards) + optional tool-free `llm/diff_review.py` |
| **M10** Git repository & pull request integration | Engineering | **Completed and verified** | `git_review.py`, `reporting.py`, `diff`/`review` CLI, `docs/examples/skill-review.yml` |
| **M11** Evaluation & competitive benchmarking | Engineering / Empirical | **Partially implemented** | Automated harness (`scripts/eval_review.py`) and manifest (`eval/review_manifest.json`) verified (8/8 offline controls); full 20-case licensed corpus expansion & competitor benchmark runs remain |
| **M12** Developer preview & open-source readiness | Engineering | **Completed and verified** | `README.md`, `CONTRIBUTING.md`, `SECURITY.md`, `docs/{threat-model,limitations,evaluation}.md`, `examples/skill-update-demo/`, packaging tests passing |
| **M13** External developer validation | Empirical product validation | **Blocked (external participants)** | Pilot protocol & reviewer worksheet in `docs/validation/`; requires external outreach authorization and real participants |
| **M14** Security regression checks | Engineering | **Completed and verified** | `expectations.py` typed static policy (`[expectations]` / `[review]`) with explicit `unknown` outcomes |
