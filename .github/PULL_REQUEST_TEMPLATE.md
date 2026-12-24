## Summary

## Verification

- [ ] `python scripts/ci.py lint`
- [ ] `python scripts/ci.py types`
- [ ] `python scripts/ci.py imports`
- [ ] `python -m pytest -q`
- [ ] `python scripts/ci.py pr` when the change touches production code or quality gates

## Checklist

- [ ] The change stays within the current architecture and does not execute skill fixture code
- [ ] Tests cover the changed behavior
- [ ] Documentation was updated if a public command, report, or install step changed
- [ ] Evaluation methodology and datasets were left unchanged unless this PR is explicitly about evaluation
