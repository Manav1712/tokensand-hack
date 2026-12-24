# Open-source readiness handoff

Date: 2026-12-23. This report covers OSS-01 through OSS-09. It does not mark architectural milestones complete.

## Tasks completed

| ID | Result |
| --- | --- |
| OSS-01 | Repository audited. Inventory in `docs/repository-inventory.md`. Leftover root Docker contexts and ClickHouse editor setting removed. |
| OSS-02 | `AGENTS.md` added. Stale detonation comments corrected. Quality gates unchanged. |
| OSS-03 | Package metadata filled in. Wheel and sdist built and installed in clean virtualenvs. PyPI name research in `docs/packaging.md`. |
| OSS-04 | CLI help, `--version`, doctor diagnostics, and usage errors improved. Public scan/diff/review contracts kept. |
| OSS-05 | MIT `LICENSE` prepared for review. `NOTICE`, `CONTRIBUTING.md`, `SECURITY.md`, `CHANGELOG.md`, and GitHub templates added. |
| OSS-06 | Mintlify source added under `docs/site/`. Local preview, `mint validate`, and `mint broken-links` succeeded. Site was not deployed. |
| OSS-07 | Demonstration examples added with genuine command output. GitHub Actions example no longer installs the colliding PyPI name. |
| OSS-08 | Packaging and docs CI jobs added. Release, build, validation, publish, and docs-deploy procedures documented in `docs/release.md`. Nothing was published. |
| OSS-09 | Full sprint reviewed against `main`. Evaluation files and architectural milestone documents were left unchanged. |

## Important changes and rationale

- Removed the superseded root `docker/` tree after pointing the observe Docker test at the packaged context.
- Kept deferred detonation modules, evaluation harnesses, ADRs, and the historical `demo/` visualization.
- Documented the PyPI collision instead of renaming the import package or CLI.
- Added help text and diagnostics without changing verdict or review exit-code contracts.

## Verification commands and results

Baseline on `main` at `028ead9`:

- `python scripts/ci.py lint` passed
- `python scripts/ci.py types` → `Success: no issues found in 33 source files`
- `python scripts/ci.py imports` → `Contracts: 3 kept, 0 broken`
- `python -m pytest -q` → `582 passed, 26 deselected`

After the sprint branch:

- `python scripts/ci.py pr` passed (`611 passed, 4 deselected` in the coverage run)
- `python -m pytest -o addopts= -m packaging -q` → `4 passed`
- `python -m build` produced a wheel and sdist
- Isolated wheel and sdist installs ran `--version`, `doctor`, and `scan`
- Example `diff` commands produced the reports recorded under `examples/`
- `python scripts/eval_review.py` → `8/8 passed`
- `mint validate` and `mint broken-links` passed from `docs/site/`

## Pull requests

Merge in this order:

1. https://github.com/Manav1712/tokensand-hack/pull/25 — cleanup and engineering quality
2. https://github.com/Manav1712/tokensand-hack/pull/26 — packaging and CLI
3. https://github.com/Manav1712/tokensand-hack/pull/28 — community files and documentation
4. https://github.com/Manav1712/tokensand-hack/pull/29 — examples, CI, and release preparation

## Remaining defects and limitations

- Public PyPI install is blocked by the `skill-warden` name collision.
- `docs/examples/skill-review.yml` still contains a `COMMIT` placeholder that a consumer must replace.
- `diff` and `review` do not read user `[scan]` / `[static]` config.
- `scan --out` always writes JSON.
- `[detonation]` config keys are accepted and unused.
- Docker detonation remains deferred and fails closed.
- M11 corpus expansion, competitor benchmarks, and M13 external validation remain outside this sprint.

## Maintainer decisions required

1. Choose and recheck a PyPI distribution name. Recommendation: `agent-skill-warden`. Keep `skill_warden` and `skill-warden` unless there is a strong reason to change them.
2. Confirm the MIT copyright line.
3. Decide whether to rename the GitHub repository later. This sprint did not rename it.
4. Decide whether `demo/` stays in the public tree.
5. Create PyPI and documentation hosting accounts only when ready to publish.

## Documentation preview

```bash
cd docs/site
mint dev
```

Then open `http://localhost:3000`. Do not run `mint deploy` until a hosting account exists.

## Installation

```bash
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/skill-warden doctor
```

Do not run `pip install skill-warden`.

From a locally built wheel:

```bash
python -m build
python3 -m venv /tmp/skill-warden-venv
/tmp/skill-warden-venv/bin/pip install dist/skill_warden-0.1.0-py3-none-any.whl
```

## Release blockers

- No approved non-colliding distribution name
- License copyright line not confirmed
- No published wheel or documentation site
- GitHub Actions example still needs a pinned trusted install source
