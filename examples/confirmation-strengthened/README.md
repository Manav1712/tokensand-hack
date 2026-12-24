# Confirmation requirement strengthened

The candidate adds an explicit confirmation requirement before `git push`. Skill Warden reports **SAFEGUARD ADDED**.

## Command

```bash
skill-warden diff \
  examples/confirmation-strengthened/previous/git-pub \
  examples/confirmation-strengthened/candidate/git-pub
```

## Terminal output

```text
Skill update review
Base       examples/confirmation-strengthened/previous/git-pub
Head       examples/confirmation-strengthened/candidate/git-pub
1 skills compared
1 changed
0 unchanged

SAFEGUARD ADDED
git-pub
  Confirmation now required before git_push
  Evidence: SKILL.md:5

Coverage
  Static analysis complete
  Semantic analysis disabled
  Runtime behavior not evaluated
```

## Markdown output

```bash
skill-warden diff \
  examples/confirmation-strengthened/previous/git-pub \
  examples/confirmation-strengthened/candidate/git-pub \
  --format markdown
```

```markdown
## Skill update review

- **Mode:** `local_diff`
- **Base:** `examples/confirmation-strengthened/previous/git-pub`
- **Head:** `examples/confirmation-strengthened/candidate/git-pub`
- **Skills:** 1 compared (0 added, 0 removed, 1 changed, 0 unchanged)

### Safeguard Added

- **git-pub**
  - Confirmation now required before git_push — `SKILL.md:5`

### Coverage

- Static analysis: **complete**
- Semantic analysis: **disabled**
- Runtime behavior: **not evaluated**
```
