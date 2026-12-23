# External Developer Validation Protocol (M13)

**Status:** Pending external developer participation. No external feedback has been collected or simulated.

## Objective

Test whether Skill Warden's change-review report reduces human review time and improves detection of security-relevant skill changes compared to ordinary `git diff`.

## Prospective Participant Repositories (Outreach Requires Separate Authorization)

- `axross/nakami`
- `sudeepgupta90/my-ai-marketplace`
- `open-edge-platform/skills`
- `a-tokyo/agent-skills-harness`
- `mattjmcnaughton/skills`
- `tomimor/skills`

*(Listed solely as prospective outreach candidates; none are current users or endorsers.)*

## Study Design

1. Select matched historical skill-update PRs/commits from two distinct sets (Set A and Set B) so participants never review the same diff twice.
2. Half of participants review Set A with `git diff` only and Set B with `git diff` + `skill-warden review`; the other half reverse the order.
3. Record time taken, missed material changes, false alarms, and decision changes using `docs/validation/reviewer-worksheet.md`.

## Target Validation Criteria

- 5 real developers reviewing realistic skill updates.
- Approximately 30% median review-time reduction without reducing correct review decisions.
- 2 independent maintainers requesting another report or adopting the workflow.
