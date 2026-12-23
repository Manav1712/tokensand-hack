# Evaluation Methodology and Measured Results

## 1. Change-Review Evaluation (`scripts/eval_review.py`)

Run offline with zero external model calls:

```bash
.venv/bin/python scripts/eval_review.py
```

Manifest: `eval/review_manifest.json` (versioned `skill-warden/review-eval@1`).
- Real historical upstream commits are tracked separately under `historical_references` (pinned SHAs/issues) and are never conflated with synthetic controls.
- Self-contained offline cases are split into `dev` (4 cases) and `holdout` (4 cases).

### Measured Results (2026-12-23, commit `b4c2222`)

| Metric | Proposed Target | Measured (Offline Synthetic Suite) |
| --- | --- | --- |
| Material changes correctly identified | ≥ 90% | **100.0%** (5/5) |
| Routine edits unnecessarily escalated | ≤ 10% | **0.0%** (0/3) |
| Valid evidence locations | 100% | **100.0%** |
| Failed required analyses reported as successful | 0 | **0** |
| Stale exact-content approvals retained | 0 | **0** |
| Default external model calls | 0 | **0** |

## 2. Static Benign Corpus Ratchet (`scripts/eval.py`)

Baseline recorded in `eval/baseline.json` over `fixtures/benign/` (9 skills: 3 Apache-2.0 vendored + 6 lookalikes):
- `allow`: 6
- `ask`: 1 (`aws-helper`, credential access)
- `block`: 2 (`git-hooks-installer`, `dotfile-manager`, persistence outside skill)

## 3. Remaining Evaluation Work

- Expanding `eval/review_manifest.json` to ≥20 full local snapshots from ≥5 independent licensed repositories (with holdout repositories kept strictly separate from rule development).
- Expanding `fixtures/benign/` toward ~50 complete licensed skills (referencing the 16 Apache-2.0 skills in open PR #22 once license-checked against the revised baseline).
- Running pinned competitor comparisons (ordinary `git diff`, Skillfrisk, SkilLock, NVIDIA SkillSpector) on identical static inputs.
