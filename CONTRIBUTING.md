# Contributing to Skill Warden

## Development Setup

```bash
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
```

## Running Local Checks

All CI checks live in `scripts/ci.py`:

```bash
.venv/bin/python scripts/ci.py lint
.venv/bin/python scripts/ci.py types
.venv/bin/python scripts/ci.py imports
.venv/bin/python -m pytest -q
.venv/bin/python scripts/eval_review.py
```

For the full PR gate (lint, strict mypy, import-linter, branch coverage, and diff-scoped mutation testing):

```bash
.venv/bin/python scripts/ci.py pr
```

## Engineering Rules

1. **Skills are untrusted data.** Never execute reviewed skill code, never add skill directories to `sys.path`, and never let skill contents control scanner configuration or suppress rules.
2. **Only `policy.py` constructs `Verdict`.** Enforced by `tests/test_verdict_source.py`.
3. **Pure domain modules.** `comparison.py`, `instructions.py`, `capabilities.py`, `references.py`, `snapshot.py`, and `expectations.py` must not import `cli`, SQLite, or model-provider SDKs.
4. **Inert fixtures only.** Use `example.invalid`, `EXAMPLE_TOKEN`, and fake values. Never commit real credentials or live malware.
5. **Every new rule or detector ships with tests.** Include both positive and negative cases, plus directionality checks for instruction safeguards.
