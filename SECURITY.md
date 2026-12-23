# Security Policy

## Reporting a Vulnerability or Scanner Bypass

Do not open public issues for exploitable scanner bypasses, path-traversal bugs, report-injection bugs, or secret leaks. Contact the repository maintainers privately through GitHub Security Advisories for this repository.

## Security Boundaries

Skill Warden treats every reviewed skill directory, Git object, supporting document, scanner output, and optional model response as untrusted data:

- **No execution of target skills.** Packages are read as immutable bytes via `snapshot.py` or read-only Git plumbing (`git ls-tree`, `git cat-file`). Checkout filters, submodule initialization, and skill scripts are never invoked.
- **No scanner suppression by untrusted content.** Semgrep runs with `--disable-nosem`, `--no-git-ignore`, explicit file targets, a minimal child environment (`PATH`, `HOME`, `LANG`), and a per-run liveness canary.
- **Fail closed on incomplete analysis.** Unsupported stages (including deferred `--detonate`), missing targets, intake errors, and tool timeouts cannot produce `ALLOW` and cannot be overridden by approvals.
- **Untrusted report escaping.** Terminal, Markdown, and JSON reports strip ANSI/control codes and GitHub Actions workflow commands, escape Markdown markup, and redact environment secrets.
- **Trusted policy only.** Configuration (`config.toml`), approvals (`approvals.toml`), and static review expectations are never read implicitly from a reviewed skill directory.
