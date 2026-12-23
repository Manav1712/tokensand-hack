# Threat Model

## Assets Protected

1. **Developer workstation and CI runner** executing `skill-warden`.
2. **Human reviewer attention and judgment** when reviewing skill updates in PRs or local diffs.
3. **Secrets present in the developer or CI environment** (API keys, tokens).

## Threat Actors and Attack Vectors

1. **Malicious or compromised skill update:**
   - Weakens or removes human confirmation requirements for sensitive actions (`git push`, publish, delete).
   - Expands target scope (e.g., staging to production).
   - Adds an external network destination or credential read inside a helper script while leaving `SKILL.md` unchanged.
   - Activates a previously dormant helper script by referencing it from `SKILL.md`.
2. **Scanner evasion and hostile package trees:**
   - Symlinks escaping the package root, FIFOs, oversized sparse files, invalid UTF-8 filenames, case/NFKC filename collisions.
   - Zero-width / Unicode confusable obfuscation in instructions.
   - Inline `# nosemgrep` comments or `.semgrepignore` / `.gitignore` files embedded in the skill.
3. **Report and prompt injection:**
   - ANSI escape codes, GitHub Actions workflow commands (`::error::`), or Markdown link/HTML injection embedded in skill names or excerpts.
   - Prompt injection targeting the optional tool-free LLM diff reviewer.

## Mitigations

- Immutable byte snapshots (`snapshot.py`) and read-only Git blob extraction (`git_review.py`) with zero code execution.
- Fail-closed intake caps, symlink/FIFO rejection, NFKC + `Cf` stripping, and dual frontmatter parsing.
- Semgrep invoked with `--disable-nosem`, `--no-git-ignore`, explicit targets, minimal env, and liveness canary.
- Terminal/Markdown sanitization and secret redaction before output (`reporting.py`, `redact.py`).
- Exact-content hash v2 approvals (`approvals.py`) invalidated by any single-byte package change.
- Optional LLM review is disabled by default, tool-free, canary-guarded, and location-validated.
