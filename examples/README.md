# Examples

These directories are functional demonstrations of current Skill Warden commands. They are not evaluation data and not quantitative evidence of detection quality.

All commands below were run from the repository root after a source install. None of them need an LLM API key.

| Example | What it shows |
| --- | --- |
| [ordinary-update](ordinary-update/) | A formatting-only skill edit |
| [confirmation-strengthened](confirmation-strengthened/) | A confirmation requirement added before `git push` |
| [confirmation-weakened](confirmation-weakened/) | A confirmation requirement removed before `git push` |
| [companion-reference](companion-reference/) | A referenced helper script that gained an external destination |
| [skill-update-demo](skill-update-demo/) | Confirmation waived and publish scope expanded |

See also `docs/examples/skill-review.yml` for a GitHub Actions workflow.
