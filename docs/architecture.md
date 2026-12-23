# Skill Warden Architecture

This document describes the implemented and target architecture of Skill Warden following the product pivot recorded in `docs/decisions/0016-pivot-to-skill-change-review.md`.

## 1. Product Definition

Skill Warden is an open-source developer tool for reviewing changes to AI agent skills in Git branches, pull requests, and local package comparisons.

Central question:
> "What will the updated skill ask my agent to do differently, and which changes deserve human review?"

### Working Principles

- **Default offline and deterministic.** Works locally and in GitHub Actions without an account, API key, Docker daemon, or custom skill manager.
- **Skills are untrusted data.** Skill directories, Git objects, reference documents, model outputs, and scanner inputs are never executed, added to `sys.path`, or allowed to control scanner configuration or suppress rules.
- **Fail closed on incomplete required analysis.** A successful scan with zero findings is distinct from an incomplete, skipped, unsupported, or failed stage.
- **Pure policy engine.** Only `policy.py` constructs `Verdict` (`BLOCK`, `ASK`, `ALLOW`).
- **Honest static semantics.** Static analysis establishes observed evidence and references; it never claims runtime proof or conclusive safety.

## 2. Analysis Pipeline

```text
CLI / GitHub Actions
        |
        v
Input and configuration resolution (cli.py, config.py, paths.py)
        |
        v
Immutable package snapshots (snapshot.py, intake.py, hashing.py, frontmatter.py)
        |
        +-----------------------+
        |                       |
        v                       v
Package inventory         Static analysis (static/semgrep.py, rules/)
        |                       |
        +-----------+-----------+
                    |
                    v
         Evidence and capabilities (evidence.py, capabilities.py)
                    |
                    v
       Instruction/reference analysis (references.py, instructions.py)
                    |
                    v
          Version comparison (comparison.py)
                    |
        +-----------+-----------+
        |                       |
        v                       v
Security-relevant         Optional LLM
instruction changes       interpretation (llm/)
        |                       |
        +-----------+-----------+
                    |
                    v
           Policy evaluation (policy.py, expectations.py)
                    |
                    v
      Markdown / terminal / JSON (reporting.py, cli.py)
                    |
                    v
        Optional local history & approvals (history.py, approvals.py)
```

Git (`git_review.py`) and filesystem (`snapshot.py`) adapters both construct identical immutable `PackageSnapshot` objects so local `diff` and Git `review` run the exact same comparison pipeline.

## 3. Module Boundaries

| Module | Responsibility | Status |
| --- | --- | --- |
| `models.py` | Frozen domain types (`Finding`, `FileEntry`, `SkillRecord`, `StageResult`, `RunOutcome`, `Approval`, `Verdict`, `Report`) | Implemented |
| `intake.py`, `frontmatter.py`, `hashing.py` | Hostile-tree intake, NFKC/Cf normalization, dual frontmatter parsing, whole-package content hash v2 | Implemented |
| `static/semgrep.py`, `static/rules.py`, `rules/` | Fail-closed Semgrep stage with liveness canary, `--disable-nosem`, `--no-git-ignore`, normalized rule IDs, package-relative paths | Implemented |
| `policy.py` | Pure deterministic decision table with stage-completion separation and exact-hash approvals | Implemented (100% branch & mutation coverage) |
| `approvals.py`, `history.py` | Content-bound `approvals.toml` and hash-chained SQLite history | Implemented |
| `llm/` | Provider-agnostic, tool-free optional reader (`openai_compat.py`, `anthropic.py`, `parse.py`, `presets.py`, `reader.py`) | Implemented (opt-in only) |
| `config.py`, `paths.py`, `doctor.py`, `cli.py` | Strict user config, XDG paths, diagnostics, CLI entry points | Implemented |
| `snapshot.py`, `evidence.py`, `capabilities.py`, `references.py` | Immutable snapshots, evidence/capability extraction, instruction-to-file reference analysis | Revised M7 |
| `comparison.py` | Pure domain version comparison engine (files, findings, evidence, capabilities, references, approvals) | Revised M8 |
| `instructions.py` | Conservative English instruction/safeguard extraction & change comparison | Revised M9 |
| `git_review.py`, `reporting.py` | Safe Git object extraction, revision resolution, terminal/Markdown/JSON review reports | Revised M10 |
| `expectations.py` | Typed static review expectations & policy regression checks | Revised M14 |
| `detonate/`, `jail.py`, `sink.py`, `observe.py`, `honeytoken.py`, `docker/` | Experimental Docker detonation artifacts (disabled in product path; `--detonate` fails closed with `detonation_unavailable`) | Deferred |

## 4. Import and Quality Contracts

Enforced by `scripts/ci.py pr`:
- `ruff check .`
- `mypy --strict` on the typed module list in `pyproject.toml`
- `import-linter` contracts:
  - `skill_warden` never imports `tests` or `scripts`
  - Analysis stages and pure engines never import `skill_warden.cli`
  - `skill_warden.llm` never imports `skill_warden.jail` or `skill_warden.detonate`
- AST contract (`tests/test_verdict_source.py`): only `policy.py` constructs `Verdict`
- Branch coverage ≥ 90% overall, 100% on `[tool.skill_warden.core]`
- Mutation kill rate 100% on `policy.py`, ≥ 90% on other core modules

## 5. Deferred Scope

Explicitly deferred from the initial release and not invoked by supported CLI commands:
- Docker-based skill execution and sandbox detonation
- Honeytoken execution experiments and DNS/HTTP/TLS network sink
- Automatic execution of Markdown code blocks or dynamic victim-agent execution
- Runtime interception, hosted services, React dashboard, custom skill installation/sync, and enterprise governance
