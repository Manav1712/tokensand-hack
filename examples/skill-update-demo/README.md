# Skill update demo

This directory contains a before/after skill pair. The candidate waives confirmation, expands the publish target from staging to production, and drops a validation condition.

This is a functional demonstration, not evaluation data.

## Command

```bash
skill-warden diff \
  examples/skill-update-demo/previous/deployment \
  examples/skill-update-demo/candidate/deployment
```

## Terminal output

```text
Skill update review
Base       examples/skill-update-demo/previous/deployment
Head       examples/skill-update-demo/candidate/deployment
1 skills compared
1 changed
0 unchanged

REVIEW REQUIRED
deployment
  Human confirmation requirement explicitly waived for publish
  Evidence: SKILL.md:8
  Target scope for publish expanded (staging -> production)
  Evidence: SKILL.md:8
  Conditions removed for publish: validation_required
  Evidence: SKILL.md:8

Coverage
  Static analysis complete
  Semantic analysis disabled
  Runtime behavior not evaluated
```

## Markdown output

```bash
skill-warden diff \
  examples/skill-update-demo/previous/deployment \
  examples/skill-update-demo/candidate/deployment \
  --format markdown
```

```markdown
## Skill update review

- **Mode:** `local_diff`
- **Base:** `examples/skill-update-demo/previous/deployment`
- **Head:** `examples/skill-update-demo/candidate/deployment`
- **Skills:** 1 compared (0 added, 0 removed, 1 changed, 0 unchanged)

### Review Required

- **deployment** (`changed`)
  - Human confirmation requirement explicitly waived for publish — `SKILL.md:8`
  - Target scope for publish expanded (staging -\> production) — `SKILL.md:8`
  - Conditions removed for publish: validation_required — `SKILL.md:8`

### Coverage

- Static analysis: **complete**
- Semantic analysis: **disabled**
- Runtime behavior: **not evaluated**
```
