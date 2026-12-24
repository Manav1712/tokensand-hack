# Ordinary skill update

A formatting-only edit to `SKILL.md`. Skill Warden reports the file change under **OTHER CHANGES**.

## Command

```bash
skill-warden diff \
  examples/ordinary-update/previous/notes \
  examples/ordinary-update/candidate/notes
```

## Terminal output

```text
Skill update review
Base       examples/ordinary-update/previous/notes
Head       examples/ordinary-update/candidate/notes
1 skills compared
1 changed
0 unchanged

OTHER CHANGES
notes
  Modified files: SKILL.md

Coverage
  Static analysis complete
  Semantic analysis disabled
  Runtime behavior not evaluated
```

Exit code: `0` with the default `--fail-on incomplete`.
