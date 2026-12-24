# Repository inventory

Audit date: 2026-12-23. Baseline commit: `028ead9` on `main`.

This inventory records what to retain, correct, remove, or archive. Architectural milestones, evaluation methodology, and research artifacts stay in place.

## Retain

| Path | Purpose |
| --- | --- |
| `src/skill_warden/` | Product package: intake, snapshots, comparison, instruction review, Git review, policy, CLI |
| `src/skill_warden/rules/`, `selftest/`, `schema/` | Packaged rules, doctor fixtures, history schema |
| `src/skill_warden/docker/` | Packaged Docker build contexts for deferred detonation research |
| `src/skill_warden/detonate/`, `jail.py`, `sink.py`, `observe.py`, `honeytoken.py` | Deferred detonation artifacts. Isolated from the supported product path. `--detonate` fails closed |
| `tests/` | Unit, contract, packaging, and Docker tests |
| `fixtures/` | Inert scan fixtures, rule cases, reader-injection cases, licensed benign corpus |
| `eval/`, `scripts/eval.py`, `scripts/eval_review.py` | Evaluation harness and recorded baselines. Methodology is out of scope for this sprint |
| `docs/architecture.md`, `docs/milestones.md`, `docs/progress.md`, `docs/decisions/` | Authoritative architecture and history |
| `docs/threat-model.md`, `docs/limitations.md`, `docs/evaluation.md` | Security and evaluation notes |
| `docs/validation/` | M13 pilot protocol. Empirical validation remains blocked on external participants |
| `examples/skill-update-demo/` | Existing safeguard-weakening demonstration |
| `scripts/ci.py` | Local and CI quality gates |
| `.github/workflows/` | PR and nightly jobs that call `scripts/ci.py` |

## Correct

| Item | Issue | Action |
| --- | --- | --- |
| `tests/test_observe_docker.py` | Built the observe image from the leftover root `docker/observe` tree | Pointed the test at `src/skill_warden/docker/observe` |
| `src/skill_warden/jail.py` | Docstring said detonation returns in M6 | States that detonation is deferred |
| `src/skill_warden/detonate/__init__.py` | Implied `--detonate` still runs a jail | States that the stage fails closed |
| CLI `--help` | Commands and flags have no descriptions | Add help text in OSS-04 |
| `docs/examples/skill-review.yml` | Installs `skill-warden==0.1.0` from PyPI, which currently resolves to an unrelated package | Stop instructing users to install that name from PyPI |
| `pyproject.toml` | Minimal metadata; no license, description, or URLs | Fill in OSS-03 |
| Root CLI | No `--version` | Add in OSS-04 |

## Remove

| Path | Reason |
| --- | --- |
| `docker/` (repository root) | Hackathon Alpine jail/sink leftovers. Packaged contexts in `src/skill_warden/docker/` superseded them. The observe Dockerfiles are identical. Jail and sink Dockerfiles at the root are older and unused by current code |
| `.cursor/settings.json` | Enables a ClickHouse editor plugin from the original hackathon stack. ClickHouse was removed in M2-14 |

## Archive / document, do not delete

| Path | Reason |
| --- | --- |
| `demo/` | Historical React visualization of the original scan/jail product. Architecture records the React dashboard as deferred. Keep the source; document that it is not the supported product |
| `src/skill_warden/config.py` `[detonation]` table | Parsed and accepted, but unused while detonation is deferred. Keep for the deferred design; document the limitation |
| `docs/decisions/0008`–`0013` | Historical detonation design records. ADR 0016 supersedes the product scope without deleting them |
| Apache-2.0 fixtures under `fixtures/benign/` | Third-party skills with recorded provenance in `fixtures/benign/LICENSES` |

## Licensing notes

- The repository has no root `LICENSE` file.
- `fixtures/benign/theme-factory` and `fixtures/benign/skill-creator` include Apache-2.0 `LICENSE.txt` files from `anthropics/skills`.
- `fixtures/benign/template-skill` is Apache-2.0 per `fixtures/benign/LICENSES`, covered by the skill-creator license copy.
- Lookalike skills are marked CC0-1.0 in `fixtures/benign/LICENSES`.
- No other vendored third-party source trees were found.

## Misleading or incomplete developer-facing behavior

- `pip install skill-warden` installs a different project.
- `scan --detonate` and `doctor --docker` are advertised and fail closed. That is correct; help text must say so.
- `scan --no-llm` is redundant unless `--llm` is also passed. Default scan is already offline.
- `[detonation]` config keys are accepted and unused.
- `scan --out` always writes JSON, even when `--format text`.
- `diff` and `review` do not currently read `[scan]` / `[static]` user config; they use built-in defaults unless the Python API is called directly.
- `skill-warden --version` is not implemented.
- GitHub Actions example cannot succeed against public PyPI until a distribution name is chosen.

## Historical decisions preserved

ADR 0001 through 0016, evaluation baselines, mutation/coverage gates, and deferred Docker research modules remain. This sprint does not rewrite milestone status.
