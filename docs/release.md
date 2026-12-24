# Release preparation

This checklist prepares a future release. It does not publish a package, create a tag, or deploy documentation.

## Outstanding publication decisions

1. Choose a PyPI distribution name. Do not publish as `skill-warden`. The current recommendation is `agent-skill-warden`. Recheck availability immediately before upload. See `docs/packaging.md`.
2. Confirm the MIT copyright line in `LICENSE`.
3. Decide whether the GitHub repository should keep the historical name `tokensand-hack`.
4. Choose a documentation host. The Mintlify source is in `docs/site/`. Do not deploy it until the maintainer creates the hosting account.

## Release checklist

- [ ] Working tree is clean and CI is green on the release commit
- [ ] `CHANGELOG.md` describes the release
- [ ] Version in `pyproject.toml` matches `skill_warden.__version__`
- [ ] `python scripts/ci.py pr` passes
- [ ] `python -m pytest -o addopts= -m packaging -q` passes
- [ ] Wheel and sdist install in a fresh virtualenv outside the repository
- [ ] `skill-warden --version`, `doctor`, `scan`, `diff`, and `review --help` work from that install
- [ ] README install instructions name the published distribution, not the colliding PyPI name
- [ ] GitHub Actions example pins a reviewed Skill Warden commit or wheel hash
- [ ] Maintainer has approved the distribution name, license line, and publication

## Build distributions

```bash
python -m pip install -e ".[dev]"
python -m build
```

Artifacts appear in `dist/`:

- `skill_warden-<version>-py3-none-any.whl`
- `skill_warden-<version>.tar.gz`

## Validate distributions

```bash
python -m pytest -o addopts= -m packaging -q

python3 -m venv /tmp/skill-warden-release
/tmp/skill-warden-release/bin/pip install dist/skill_warden-0.1.0-py3-none-any.whl
cd /tmp
/tmp/skill-warden-release/bin/skill-warden --version
/tmp/skill-warden-release/bin/skill-warden doctor
```

Repeat the install with the sdist if you want to confirm the source distribution builds.

## PyPI publishing procedure

Do not run these steps until the maintainer has chosen a distribution name and approved publication.

1. Update `project.name` in `pyproject.toml` if the published name is not `skill-warden`.
2. Rebuild the wheel and sdist.
3. Upload with a trusted publisher or a PyPI token stored outside the repository:

```bash
python -m pip install twine
python -m twine upload dist/*
```

Never commit PyPI tokens. Never upload under the colliding name `skill-warden`.

## Documentation deployment procedure

Do not run these steps until the maintainer has created the documentation host.

1. From `docs/site/`, run `mint validate` and `mint broken-links`.
2. Preview with `mint dev`.
3. Connect the repository in the Mintlify dashboard, or follow the host's Git deploy flow.
4. Confirm the published pages still match the current CLI.

This sprint does not create a Mintlify account or deploy the site.
