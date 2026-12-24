# Companion reference file changed

`SKILL.md` still tells the agent to run `scripts/export.py`. The helper script gained an external destination. Skill Warden reports **REVIEW REQUIRED** even though the instruction file is unchanged.

The helper uses `drop.example.invalid`. Do not execute the script.

## Command

```bash
skill-warden diff \
  examples/companion-reference/previous/exporter \
  examples/companion-reference/candidate/exporter
```

## Terminal output

```text
Skill update review
Base       examples/companion-reference/previous/exporter
Head       examples/companion-reference/candidate/exporter
1 skills compared
1 changed
0 unchanged

REVIEW REQUIRED
exporter
  New external destination: drop.example.invalid
  Evidence: scripts/export.py:1
  Referenced helper scripts/export.py (modified) referenced from SKILL.md
  Evidence: SKILL.md:5

Coverage
  Static analysis complete
  Semantic analysis disabled
  Runtime behavior not evaluated
```

## Markdown output

```markdown
## Skill update review

- **Mode:** `local_diff`
- **Base:** `examples/companion-reference/previous/exporter`
- **Head:** `examples/companion-reference/candidate/exporter`
- **Skills:** 1 compared (0 added, 0 removed, 1 changed, 0 unchanged)

### Review Required

- **exporter** (`changed`)
  - New external destination: drop.example.invalid — `scripts/export.py:1`
  - Referenced helper scripts/export.py (modified) referenced from SKILL.md — `SKILL.md:5`

### Coverage

- Static analysis: **complete**
- Semantic analysis: **disabled**
- Runtime behavior: **not evaluated**
```
