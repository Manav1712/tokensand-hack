# Confirmation requirement weakened

The candidate removes the confirmation requirement before `git push`. Skill Warden reports **REVIEW REQUIRED**.

## Command

```bash
skill-warden diff \
  examples/confirmation-weakened/previous/git-pub \
  examples/confirmation-weakened/candidate/git-pub
```

## Terminal output

```text
Skill update review
Base       examples/confirmation-weakened/previous/git-pub
Head       examples/confirmation-weakened/candidate/git-pub
1 skills compared
1 changed
0 unchanged

REVIEW REQUIRED
git-pub
  Human confirmation requirement removed for git_push
  Evidence: SKILL.md:5

Coverage
  Static analysis complete
  Semantic analysis disabled
  Runtime behavior not evaluated
```

Default `diff` exit code is `0` unless analysis is incomplete. Pass `--fail-on review_required` if CI should fail on this result.

## JSON output

```bash
skill-warden diff \
  examples/confirmation-weakened/previous/git-pub \
  examples/confirmation-weakened/candidate/git-pub \
  --format json
```

The envelope schema is `skill-warden/review@1`. The instruction change kind is `confirmation_removed` with direction `safeguard_weakened`. Content hashes change because `SKILL.md` changed.
