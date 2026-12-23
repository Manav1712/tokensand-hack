# 0016. Pivot to skill change review and supersede original M6–M10

Date: 2026-12-23
Status: Accepted
Supersedes: Original M6–M10 roadmap scope in `docs/milestones.md` (decisions 0008–0013 remain as historical design records for deferred detonation work).

## Context

Skill Warden began as a hackathon project for scanning third-party AI agent skills, and M1–M5 built a solid deterministic static-analysis core (Python CLI, whole-package intake and content hash v2, fail-closed Semgrep integration, pure policy engine, content-bound approvals, tamper-evident SQLite history, and optional tool-free LLM review).

The original M6–M10 roadmap proposed building a full Docker detonation sandbox, honeytoken home directory, DNS/HTTP/TLS network sink, victim-agent execution phase, and multi-profile evasion detection. Meanwhile, the broader ecosystem has matured around conventional one-shot skill scanning, lockfiles, and permission auditing (NVIDIA SkillSpector, Cisco Skill Scanner, Skillfrisk, SkilLock, Agent SkillGuard, Vercel Skills, Microsoft APM, NVIDIA SkillEvaluator).

In addition, inspecting `main` at commit `c81c60f` revealed that the partial M6 detonation stub ran `true` inside a container and reported `jail.ok`, while `doctor --docker` ignored its flag and exited 0.

## Decision

1. **Refocus the product on reviewing changes to AI agent skills** in Git branches, pull requests, and local package comparisons, answering: *"What will the updated skill ask my agent to do differently, and which changes deserve human review?"*
2. **Differentiate on security-relevant instruction and safeguard changes** — detecting when conditions under which sensitive actions (Git push, publication, deletion, etc.) are expected to occur are added, weakened, waived, or contradicted, alongside helper-script and supporting-document changes.
3. **Preserve the deterministic core** (intake, hash v2, Semgrep, pure policy, approvals, SQLite history, tool-free LLM adapters, property/mutation tests, import contracts).
4. **Explicitly supersede and defer original M6–M10** (Docker detonation, honeytokens, network sink, dynamic agent execution, React dashboard, hosted services). Requesting `--detonate` or `doctor --docker` fails closed with an explicit unavailable status (`detonation_unavailable`), and approvals cannot override it.
5. **Adopt revised milestones M6–M14** covering correctness restoration, immutable package snapshots & evidence, version comparison, instruction/safeguard change analysis, Git & GitHub Actions integration, reproducible evaluation, developer preview, external validation, and static security regression expectations.

## Consequences

- The default product works locally and in CI with no Docker daemon, API key, account, or custom skill manager.
- Historical M0–M5 records are preserved; original M6–M10 are explicitly retired rather than silently rewritten.
- Existing experimental Docker/sink/honeytoken modules remain isolated from the supported product path and cannot produce false `ALLOW` verdicts.
