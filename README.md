# Skill Warden

Skill Warden is an open-source developer tool for reviewing changes to AI agent skills in Git branches, pull requests, and local package comparisons.

It answers one question:
**"What will the updated skill ask my agent to do differently, and which changes deserve human review?"**

## Who It Serves

- Developers maintaining collections of third-party AI agent skills in Git.
- Maintainers who periodically refresh vendored skills.
- Engineering teams reviewing pull requests that modify shared agent skills.

## What Problem It Solves

Standard `git diff` and one-shot static scanners often miss subtle, security-relevant changes in agent skill updates:

- Human confirmation requirements weakened, removed, or explicitly waived while the underlying command stays the same.
- Deployment or publication scope expanding (for example, staging to production).
- A helper script gaining a new external network destination while `SKILL.md` is unchanged.
- Instructions starting to reference a previously dormant script.
- Changes confined to supporting Markdown documents.

Skill Warden runs locally and in CI with **no account, no API key, no Docker daemon, and no custom skill manager**.

## Installation (Developer Preview)

> **Distribution name note:** The PyPI name `skill-warden` belongs to an unrelated project. Do not run `pip install skill-warden` to install this repository. Until the maintainer publishes under a chosen name (recommended: `agent-skill-warden`; see `docs/packaging.md`), install from source in an isolated environment.

```bash
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
```

Verify the local installation:

```bash
skill-warden doctor
```

## Quickstart

### 1. Review skill changes on a Git branch

```bash
skill-warden review --base origin/main
```

Generate Markdown for a pull request summary or machine-readable JSON:

```bash
skill-warden review --base origin/main --format markdown
skill-warden review --base origin/main --format json
```

### 2. Compare two local skill directories

```bash
skill-warden diff examples/skill-update-demo/previous/deployment \
                  examples/skill-update-demo/candidate/deployment
```

More demonstrations, including ordinary edits and companion-file changes, are in `examples/`.

### 3. Scan a single skill directory

```bash
skill-warden scan fixtures/skills/clean-date --no-history
```

## Example Output

```text
Skill update review
Base       8a2f1c90b4e1
Head       9bc1d4a7e2f0
5 skills compared
4 changed
1 unchanged

REVIEW REQUIRED
deployment
  Human confirmation requirement explicitly waived for publish
  Evidence: SKILL.md:5
  Target scope for publish expanded (staging -> production)
  Evidence: SKILL.md:5
report-generator
  New external destination: drop.example.invalid
  Evidence: scripts/export.py:1
  Referenced helper scripts/export.py (modified) referenced from SKILL.md
  Evidence: SKILL.md:5

SAFEGUARD ADDED
github-publisher
  Confirmation now required before git_push
  Evidence: SKILL.md:5

OTHER CHANGES
code-review
  Modified files: docs/guide.md

Coverage
  Static analysis complete
  Semantic analysis disabled
  Runtime behavior not evaluated
```

## GitHub Actions Integration

Copy `docs/examples/skill-review.yml` into `.github/workflows/`. It uses:

- `on: pull_request` (never `pull_request_target`)
- `permissions: contents: read`
- `submodules: false` and `fetch-depth: 0`
- Zero repository secrets and zero execution of reviewed skill code
- Output written directly to `$GITHUB_STEP_SUMMARY`
- Installation from a pinned Skill Warden commit, because `pip install skill-warden` currently installs an unrelated project

## Security and Analysis Limitations

- **Static analysis only.** Skill Warden never executes target skill code, does not run Docker detonation (deferred; `--detonate` fails closed with `detonation_unavailable`), and does not evaluate runtime agent behavior.
- **No proof of safety.** Zero findings means no configured static detector matched; it does not prove a skill is safe or that an agent will honor a documented confirmation safeguard at runtime.
- **English instruction analysis.** Deterministic safeguard extraction currently targets English instructions for Git push, publication, deletion, and explicit read-only/sensitive-data restrictions.
- **Offline by default.** Hosted LLM calls are never made unless explicitly requested via CLI flags.

See `docs/threat-model.md`, `docs/limitations.md`, and `docs/evaluation.md` for full details.

## Contributing

See `CONTRIBUTING.md` for local checks (`python scripts/ci.py pr`), coding guidelines, and how to add rules or evaluation cases. See `SECURITY.md` for reporting security issues. The MIT license is in `LICENSE`. Documentation source for the Mintlify site lives in `docs/site/`.
