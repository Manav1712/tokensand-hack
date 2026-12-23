# Skill Update Demo

This directory contains a minimal before/after skill pair demonstrating safeguard weakening and scope expansion (`staging` -> `production`, confirmation explicitly waived, validation condition removed).

## Run the Demo

```bash
skill-warden diff \
  examples/skill-update-demo/previous/deployment \
  examples/skill-update-demo/candidate/deployment
```

For Markdown output:

```bash
skill-warden diff \
  examples/skill-update-demo/previous/deployment \
  examples/skill-update-demo/candidate/deployment \
  --format markdown
```
