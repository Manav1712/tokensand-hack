# Security Policy

## Supported functionality

This developer preview supports local and CI review of AI agent skill changes:

- `scan` for one skill directory
- `diff` for two local skill directories
- `review` for Git revisions
- exact-hash approvals and local scan history

Docker detonation, runtime monitoring, and hosted analysis are not supported. `--detonate` and `doctor --docker` fail closed.

There is no guaranteed response window. Reports are handled as maintainer time allows.

## Reporting a vulnerability

Do not open a public issue for an exploitable scanner bypass, path-traversal bug, report-injection bug, or secret leak.

Use GitHub Security Advisories for this repository: open the repository Security tab and choose **Report a vulnerability**.

Include:

- the affected command
- a minimal inert reproduction that does not contain real secrets or live malware
- the observed output and the output you expected

## Threat model

Skill Warden is meant to help a human reviewer notice security-relevant changes in skill updates. It is not a sandbox and not a proof of safety.

Protected assets:

1. The developer workstation or CI runner executing `skill-warden`
2. Reviewer attention when reading a report
3. Secrets present in the developer or CI environment

Relevant attackers and inputs:

- a malicious or compromised skill update
- a hostile package tree: symlinks, FIFOs, oversized files, Unicode filename collisions
- report injection through skill names, excerpts, or Markdown
- prompt injection against the optional tool-free LLM reader

## Security boundaries

- Skill directories, Git objects, supporting documents, scanner output, and optional model responses are untrusted data.
- Target skill code is never executed. Snapshots read bytes; Git review uses read-only plumbing.
- Semgrep runs with `--disable-nosem`, `--no-git-ignore`, explicit file targets, a minimal child environment, and a per-run liveness canary.
- Incomplete analysis cannot produce `ALLOW` and cannot be overridden by approvals.
- Terminal, Markdown, and JSON reports strip control codes, escape markup, and redact environment secrets.
- User config, approvals, and expectations are never read implicitly from a reviewed skill directory.

## Limitations

- Static analysis only. A clean report does not prove a skill is safe or that an agent will honor a documented confirmation step.
- Deterministic instruction extraction currently targets English instructions for Git push, publication, deletion, and explicit read-only or sensitive-data restrictions.
- Optional LLM review is off by default, non-deterministic, and never grants approvals.
- See `docs/threat-model.md` and `docs/limitations.md` for the current engineering notes.
