# Skill Warden Milestones and Migration Roadmap

This document reconciles the historical milestones (M0–M5 and superseded M6–M10) with the actual repository state, and defines the revised roadmap (M6–M14) for Skill Warden as an AI agent skill change-review tool.

See `docs/decisions/0016-pivot-to-skill-change-review.md` for the supersession record.

---

## Historical Milestone Reconciliation

Verified independently against `main` at commit `c81c60f` (`.venv/bin/python -m pytest -q`: 534 passed, 26 deselected; `scripts/ci.py lint`, `types`, `imports` all passing).

| Historical ID | Original Intention | Current Implementation | Supporting Files | Tests & Evidence | Remaining Gaps | Disposition | Revised Destination |
| --- | --- | --- | --- | --- | --- | --- | --- |
| **M0** | Hackathon baseline (ClickHouse + Docker jail + Semgrep) | Superseded and removed in M2-14 | Git history (`8a0f168`) | Historical 169 tests | None | Preserved as history | Historical baseline |
| **M1** | Walking skeleton CLI (`scan`, exit codes, JSON, SQLite history, wheel install) | Implemented; ClickHouse removed | `cli.py`, `pipeline.py`, `history.py`, `pyproject.toml` | `test_cli_scan.py`, `test_skeleton.py`, `test_packaging.py` | Packaging smoke test run under `-m packaging` | **Preserved** | Foundation |
| **M2** | Fail-closed core (intake, hash v2, dual frontmatter, fail-closed Semgrep, pure policy, CI gates) | Implemented with 100% core coverage and mutation gates | `intake.py`, `frontmatter.py`, `hashing.py`, `static/semgrep.py`, `policy.py`, `scripts/ci.py` | `test_intake.py`, `test_hashing.py`, `test_frontmatter.py`, `test_hostile_trees.py`, `test_static_semgrep.py`, `test_policy.py` | Semgrep rule IDs had path prefixes and temp-dir file paths; `# nosemgrep` not disabled; stage completion tied to synthetic `*.ok` findings | **Preserved & Extended** | Fixed in **M6.2, M6.4** |
| **M3** | Static detection packs, benign corpus, eval ratchet, metamorphic tests | Implemented (8 rule packs, 9 benign fixtures, metamorphic harness) | `src/skill_warden/rules/*.yaml`, `corpus.py`, `scripts/eval.py`, `eval/baseline.json`, `fixtures/benign/` | `test_rules.py`, `test_bundled_rules.py`, `test_golden.py`, `test_metamorphic.py`, `test_benign_ratchet.py` | Benign corpus is small (9 skills); PR #22 had 16 Apache-2.0 skills not yet reconciled | **Preserved & Extended** | Extended in **M11** |
| **M4** | Optional tool-free LLM reader, strict config, `init`, `doctor`, nightly job | Implemented | `llm/*.py`, `config.py`, `paths.py`, `doctor.py` | `test_llm_*.py`, `test_reader_injection.py`, `test_config.py`, `test_doctor.py`, `test_preflight.py` | Several `config.toml` options were not wired into `cli.py`/`pipeline.py`; `doctor --docker` ignored its flag | **Preserved & Extended** | Fixed in **M6.3**; repurposed in **M9.4** |
| **M5** | Content-hash approvals (`approvals.toml`), chained SQLite history, `approve`/`approvals`/`history`/`show` | Implemented | `approvals.py`, `history.py`, `schema/history.sql`, `cli.py` | `test_approvals.py`, `test_history.py`, `test_cli_commands.py` | Needs explicit compatibility with version comparison and detector/rule versions | **Preserved & Extended** | Extended in **M8.4** |
| **Old M6** | Safe Docker detonation (per-run sink, Debian jail, runc floor, observer channel, bounded capture, `doctor --docker`) | Partial stub: `detonate/stage.py` ran `true` and returned `jail.ok`; `doctor --docker` ignored flag | `detonate/stage.py`, `detonate/isolation.py`, `jail.py`, `sink.py`, `observe.py`, `docker/` | `test_detonate_stage.py`, `test_isolation.py`, `test_sink.py`, `test_observe.py` | Placeholder execution produced false `ALLOW`; sandbox unfinished | **Superseded / Deferred** | Disabled fail-closed in **M6.1**; sandbox deferred |
| **Old M7** | Detonation theft channels (lived-in home, value-flow canaries, persistence markers, time budgets, eval matrix) | Only hackathon `honeytoken.py` and `observe.py` existed | `honeytoken.py`, `observe.py` | `test_honeytoken.py`, `test_observe.py` | Not implemented | **Superseded / Deferred** | Deferred |
| **Old M8** | v0.2.0 release packaging & docs | Not started (`README.md` was 1 line) | `README.md`, `pyproject.toml` | None | Docs, license, PyPI naming check, demo | **Superseded** | Replaced by **M12** |
| **Old M9** | Victim-agent phase (`--detonate=agent`) | Not started | None | None | Not implemented | **Superseded / Deferred** | Deferred |
| **Old M10** | Evasion-resistant detonation (TLS sink, profiles, clock skew) | Not started | None | None | Not implemented | **Superseded / Deferred** | Deferred |

### Open PR Disposition (at migration start)

- **PR #20** (`Audit milestone 2 against the architecture`): Outdated pre-M2-14 audit doc and a detonation test expecting old `jail.detonate`; superseded by `c81c60f` and revised M6.
- **PR #21** (`Load jail and sink Docker contexts from the package`): Contexts already landed in `src/skill_warden/docker/` in `c81c60f`; remaining detonation work is deferred.
- **PR #22** (`Add the M3-01 benign corpus`): Contains 16 Apache-2.0 vendored skills and 6 lookalikes; not blindly merged, used as a reference for expanding the benign corpus in M11.

---

## Revised Roadmap (M6–M14)

### M6 — Restore correctness and migrate the architecture
- **M6.1** Disable unsupported detonation path (`detonation_unavailable`, never `jail.ok`), verify approvals cannot override it, make `doctor --docker` fail closed.
- **M6.2** Separate stage completion from findings (`StageResult` statuses `complete`/`ok`/`skipped`/`unsupported`/`partial`/`failed`/`timeout`, target lists, `RunOutcome.stage_results`).
- **M6.3** Audit and wire all supported config options (`scan.timeout_seconds`, `scan.short_circuit`, `intake.*`, `static.*`), ensure LLM calls remain strictly opt-in.
- **M6.4** Stabilize Semgrep integration (stable rule IDs without path prefixes, package-relative paths, `--disable-nosem`, `--no-git-ignore`, target coverage).
- **M6.5** Reconcile architecture, milestones, progress, and ADRs.

### M7 — Package snapshots and evidence infrastructure
- **M7.1** Immutable `PackageSnapshot` capturing file bytes, per-file hashes, executable metadata, revision, intake limitations, and `content_hash_v2` over the same captured bytes.
- **M7.2** Shared `Evidence` and `SourceLocation` representation distinct from `Finding`.
- **M7.3** Static `Capability` extraction with explicit observation basis.
- **M7.4** Instruction-to-file reference analysis distinguishing existing, unresolved, example, and unsupported dynamic references.

### M8 — Version comparison engine
- **M8.1** File-level comparison (added, removed, modified, executable-bit, binary, unchanged).
- **M8.2** Evidence, capability, and finding comparison with line-shift-tolerant stable identities and analysis-profile compatibility checks.
- **M8.3** Reference-aware comparison (changed/added/removed helpers and supporting docs).
- **M8.4** Exact-hash approval compatibility and separate display of existing unresolved findings.
- CLI: `skill-warden diff <previous> <candidate>`.

### M9 — Security-relevant instruction change analysis
- **M9.1** Structured `InstructionEvidence` (`action`, `target`, `requirement`, `conditions`, `evidence`, `confidence`).
- **M9.2** Conservative deterministic English extractor for Git push, publication, and deletion (handling negation, prohibitions, conditionals, code fences, contradictions).
- **M9.3** Safeguard comparison with before/after evidence and directionality correctness.
- **M9.4** Optional tool-free LLM semantic explanation of difficult instruction changes (disabled by default, location-validated, clearly labeled).
- **M9.5** Flagship demonstration cases (confirmation change + reversed synthetic control, security-language strengthening, batch skill refresh).

### M10 — Git repository and pull request integration
- **M10.1** Git revision resolution (`--base`, `--head`, merge-base vs explicit, immutable SHAs, renames, shallow checkouts, working-tree mode).
- **M10.2** Safe Git object extraction (no script execution, no submodule init, no checkout filters; detects unsupported submodules and lockfile-only changes).
- **M10.3** Developer-facing terminal and Markdown reports with untrusted-text escaping/redaction.
- **M10.4** Versioned JSON review envelope (`skill-warden/review@1`) separating advisory vs enforcement outcomes.
- **M10.5** Minimal safe GitHub Actions workflow example.
- CLI: `skill-warden review --base <rev> [--head <rev>] [--format text|markdown|json]`.

### M11 — Evaluation and competitive benchmarking
- **M11.1** Versioned evaluation dataset manifest (`eval/review_manifest.json`) with train/holdout split and explicit real vs synthetic labels.
- **M11.2** Expanded benign corpus with documented acceptance rationale.
- **M11.3** Automated review evaluation harness (`scripts/eval_review.py`) with per-category metrics, latency, and JSON/Markdown reports.
- **M11.4** Competitor comparison methodology and recorded results for available baselines.

### M12 — Developer preview and open-source readiness
- **M12.1** PyPI naming collision note and distribution recommendation.
- **M12.2** Plain-language `README.md`, `CONTRIBUTING.md`, `SECURITY.md`, `docs/threat-model.md`, `docs/limitations.md`, `docs/evaluation.md`.
- **M12.3** Clean packaging and CI verification (`pytest -m packaging`, `scripts/ci.py pr`).
- **M12.4** Self-contained demonstration fixture set and actual generated reports.

### M13 — External developer validation
- Pilot protocol and reviewer worksheet for external maintainers (status: **Pending external developer participation**).

### M14 — Security regression checks
- Typed static review expectations (`[expectations]` / `[review]`) loaded from independently controlled policy files, deterministic evaluation, explicit unknown results, and CI enforcement.
