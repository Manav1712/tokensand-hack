# Packaging and distribution name

This note records the OSS-03 packaging audit. It does not publish a package.

## Current package

| Item | Value |
| --- | --- |
| Distribution name in `pyproject.toml` | `skill-warden` |
| Import package | `skill_warden` |
| CLI command | `skill-warden` |
| Version | `0.1.0` in both `pyproject.toml` and `skill_warden.__version__` |
| Python | `>=3.11` |
| Runtime dependencies | `httpx`, `pyyaml`, `semgrep>=1.180,<2` |
| Optional extra | `anthropic` |

Hatchling builds the wheel from `src/skill_warden`, including bundled Semgrep rules, doctor self-tests, history schema, and deferred Docker contexts.

## PyPI name collision

Verified on 2026-12-23:

- `https://pypi.org/project/skill-warden/` exists.
- Owner: W3OSC / PyPI user `forefy`.
- Latest release: `1.0.1` (2026-05-12).
- Summary: unrelated static scanner for AI skills, with its own `skill-warden` CLI.
- PEP 503 normalization means `skill_warden`, `skill-warden`, and `skillwarden` are the same distribution name.

Do **not** `pip install skill-warden` to install this repository. That command installs the unrelated project.

This sprint does not install that package.

## Alternative names checked

PyPI JSON lookups on 2026-12-23. HTTP 404 means the normalized name was unused at lookup time. Availability can change.

| Candidate | PyPI lookup | Notes |
| --- | --- | --- |
| `agent-skill-warden` | 404 | Already mentioned in the README. Keeps the product name. |
| `skill-diff-warden` | 404 | Emphasizes comparison, less accurate for `scan`. |
| `skill-change-warden` | 404 | Close to the product question. |
| `skill-review-warden` | 404 | Clear, slightly longer. |
| `skill-update-warden` | 404 | Clear for the review workflow. |
| `skill-change-review` | 404 | Descriptive, drops the Warden name. |
| `agent-skill-review` | 404 | Descriptive, drops the Warden name. |
| `skillwarden-cli` | 404 | Avoids some confusion, still close to the taken name. |

## Recommendation for the maintainer

1. Keep the import namespace `skill_warden` and the CLI command `skill-warden`.
2. Do not publish under `skill-warden`.
3. Preferred distribution name: **`agent-skill-warden`**. It keeps the product name, was already listed as an example in the README, and was unused on PyPI at lookup time.
4. Recheck the chosen name immediately before the first upload.
5. Document the CLI command collision: both this project and the unrelated PyPI package install a `skill-warden` executable. Users should not install both into the same environment.

Until the maintainer chooses a name, install from a local checkout or a built wheel produced from this repository.

## Build and validate locally

```bash
python -m pip install -e ".[dev]"
python -m build
python -m pytest -o addopts= -m packaging -q
```

Do not upload to PyPI from this sprint.
