# Contributing to Skill Warden

Skill Warden is a small independent project. Focused changes are easier to review than broad rewrites.

Read `AGENTS.md`, `docs/architecture.md`, and `docs/open-source-readiness.md` before changing product behavior. Architectural milestones in `docs/milestones.md` stay authoritative.

## Development setup

```bash
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/skill-warden doctor
```

Python 3.11 or newer is required. The default commands do not need an API key, Docker, or a hosted account.

## Running tests

```bash
.venv/bin/python -m pytest -q
.venv/bin/python scripts/eval_review.py
.venv/bin/python -m pytest -o addopts= -m packaging -q
```

The full PR gate is:

```bash
.venv/bin/python scripts/ci.py pr
```

That command runs Ruff, strict mypy on the configured module list, import-linter, branch coverage, and diff-scoped mutation testing.

## Code quality expectations

- Match the existing module style. Prefer a small, direct change.
- Keep public CLI contracts stable unless a documented bug requires a change.
- Do not weaken coverage, mutation, or import-linter gates to make CI pass.
- Comments should explain security invariants, non-obvious decisions, edge cases, and trade-offs.

## Architecture boundaries

1. Skills are untrusted data. Never execute reviewed skill code, never add skill directories to `sys.path`, and never let skill contents control scanner configuration or suppress rules.
2. Only `policy.py` constructs `Verdict`.
3. Pure domain modules (`comparison.py`, `instructions.py`, `capabilities.py`, `references.py`, `snapshot.py`, `expectations.py`) must not import the CLI, SQLite, or model-provider SDKs.
4. Docker detonation is deferred. `--detonate` and `doctor --docker` must fail closed.
5. Use inert fixtures only: `example.invalid`, `EXAMPLE_TOKEN`, and fake values. Never commit real credentials or live malware.
6. Never execute scripts or instructions contained in skill fixtures.

## How to submit a focused change

1. Open an issue if the change is more than a small fix.
2. Branch from `main`.
3. Keep the diff limited to one concern.
4. Add or update tests for the behavior you change.
5. Run `python scripts/ci.py pr`.
6. Open a pull request that describes the user-visible effect and the verification you ran.

## Rules and regression tests

Every new Semgrep rule or detector needs:

- a positive fixture that must match
- a negative fixture that must not match
- a unit or golden test that names the stable rule identifier

Instruction-safeguard changes also need directionality checks: confirmation added, removed, weakened, and strengthened.

Do not change evaluation methodology, datasets, or benchmark acceptance criteria in a documentation or packaging pull request.

## License

By contributing, you agree that your contributions are licensed under the MIT License in `LICENSE`. Third-party fixtures keep their original licenses; see `NOTICE`.
