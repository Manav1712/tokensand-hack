"""The skill-warden command line."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Literal, Never
from uuid import UUID

from skill_warden import __version__
from skill_warden.approvals import ApprovalsError, ApprovalStore, new_approval
from skill_warden.config import ConfigError, load_config, template
from skill_warden.doctor import run_doctor
from skill_warden.errors import NoSkillError
from skill_warden.git_review import GitReviewError, diff_local_packages, review_git_repo
from skill_warden.history import get_run, list_runs, verify
from skill_warden.intake import discover
from skill_warden.llm.anthropic import AnthropicClient
from skill_warden.llm.openai_compat import OpenAICompatClient
from skill_warden.llm.presets import known, preset
from skill_warden.llm.reader import SkillReader
from skill_warden.models import Report, Severity
from skill_warden.paths import config_file
from skill_warden.pipeline import guarded_render, scan
from skill_warden.redact import redact
from skill_warden.reporting import (
    render_review_json,
    render_review_markdown,
    render_review_text,
    review_exit_code,
)
from skill_warden.static.rules import rules_sha256
from skill_warden.static.semgrep import resolve_binary

_EXIT = {"ALLOW": 0, "ASK": 10, "BLOCK": 20}
_SECRET_PARTS = ("KEY", "TOKEN", "SECRET", "PASSWORD", "CREDENTIAL")
_SENT = ("canary_egress", "canary_argv", "canary_file", "canary_output")
_USAGE = (
    "usage: skill-warden {scan,diff,review,init,doctor,history,show,approve,approvals} ..."
)
_EPILOG = """\
Exit codes:
  scan: 0 ALLOW, 10 ASK, 20 BLOCK, 2 usage or configuration error
  diff/review: 0 complete, 10 review required when --fail-on review_required, 20 incomplete analysis, 2 usage error
  doctor/history --verify: 0 ok, 1 check failed

Defaults: scan, diff, and review stay offline unless --llm is passed. --detonate is deferred and fails closed.
PyPI name skill-warden currently belongs to an unrelated project. Install this repository from source until a distribution name is chosen.
"""
Confirm = Callable[[str], bool]


class _Usage(Exception):
    pass


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> Never:
        raise _Usage(message)


def main(argv: Sequence[str] | None = None, *, confirm: Confirm | None = None) -> int:
    args_list = list(sys.argv[1:] if argv is None else argv)
    if args_list in (["--version"], ["-V"]):
        print(f"skill-warden {__version__}")
        return 0
    parser = _parser()
    try:
        args = parser.parse_args(args_list)
        if args.command == "init":
            return _init()
        if args.command == "doctor":
            return run_doctor(_doctor_reader(args), docker=args.docker)
        if args.command == "history":
            return _history_command(args.limit, args.verify)
        if args.command == "show":
            return _show(args.run_id)
        if args.command == "approve":
            return _approve(args.run_id, args.reason, list(args.accept), confirm)
        if args.command == "approvals":
            return _approvals_command(args.approvals_command, getattr(args, "approval_id", ""))
        if args.command == "diff":
            return _diff_command(args)
        if args.command == "review":
            return _review_command(args)
        config = load_config(Path(args.config) if args.config else None)
        paths = _skill_paths(args.paths, config, installed=args.installed)
        reader = None if args.no_llm else build_reader(args.llm, args.llm_base_url, args.llm_key_env)
        timeout: float | Literal["auto"] = (
            "auto"
            if config.scan.timeout_seconds == "auto"
            else float(config.scan.timeout_seconds)
        )
        if args.timeout:
            timeout = float(args.timeout)
        rules = [Path(item) for item in (*config.static.extra_configs, *args.rules)]
        full = args.full or not config.scan.short_circuit
        semgrep_path = Path(config.static.semgrep_path) if config.static.semgrep_path else None
    except _Usage as exc:
        message = redact(str(exc), _secrets())
        print(_USAGE, file=sys.stderr)
        print(f"skill-warden: {message}", file=sys.stderr)
        return 2
    except ConfigError as exc:
        if exc.key_path == "config":
            print("skill-warden: could not read or parse the config file", file=sys.stderr)
        else:
            print(f"skill-warden: unknown or invalid config key {exc.key_path}", file=sys.stderr)
        return 2
    except ValueError:
        print("skill-warden: --timeout must be a number of seconds", file=sys.stderr)
        return 2
    except ApprovalsError as exc:
        print(f"skill-warden: {exc.message}", file=sys.stderr)
        return 2
    calls = len(paths) if reader is not None else 0
    if _preflight(len(paths), calls, reader, args.detonate, config.scan.max_model_calls, args.yes, confirm):
        return 2
    try:
        reports = scan(
            paths,
            llm=reader,
            detonate=args.detonate,
            history=not args.no_history and config.scan.history,
            full=full,
            timeout=timeout,
            rules=rules,
            max_files=config.intake.max_files,
            max_total_bytes=config.intake.max_total_bytes,
            max_file_bytes=config.intake.max_file_bytes,
            static_timeout=config.static.timeout_seconds,
            semgrep_path=semgrep_path,
        )
    except ApprovalsError as exc:
        print(f"skill-warden: {exc.message}", file=sys.stderr)
        return 2
    rendered = guarded_render(redact(_render(args.format, paths, reports), _secrets()), _secrets())
    if args.out:
        Path(args.out).write_text(rendered if args.format == "json" else _render("json", paths, reports), encoding="utf-8")
    sys.stdout.write(rendered)
    return _exit_code(reports)


def build_reader(llm: str | None, base_url: str | None, key_env: str | None) -> SkillReader | None:
    """Build a reader from PROVIDER:MODEL. None when --llm was omitted."""
    if llm is None:
        return None
    provider, separator, model = llm.partition(":")
    if not separator or not provider or not model or not known(provider):
        raise _Usage("--llm must be PROVIDER:MODEL")
    chosen = preset(provider)
    url = base_url or chosen.base_url
    if chosen.requires_base_url and not url:
        raise _Usage("--llm-base-url is required with --llm")
    variable = key_env or chosen.api_key_env
    if chosen.requires_key and not variable:
        raise _Usage("--llm-key-env is required with --llm")
    api_key = ""
    if variable:
        api_key = os.environ.get(variable, "")
        if chosen.requires_key and not api_key:
            raise _Usage(f"{variable} is not set")
        if key_env and not api_key:
            raise _Usage(f"{variable} is not set")
    if provider == "anthropic":
        client: object = AnthropicClient(model=model, api_key=api_key)
    elif url is None:
        raise _Usage("--llm-base-url is required with --llm")
    else:
        client = OpenAICompatClient(
            base_url=url,
            model=model,
            api_key=api_key or None,
            token_param=chosen.token_param,
            json_mode=chosen.json_mode,
            label=f"{provider}:{model}",
        )
    return SkillReader(client)


def _parser() -> _Parser:
    parser = _Parser(
        prog="skill-warden",
        description="Review changes to AI agent skills.",
        epilog=_EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--version", action="store_true", help="print the installed version and exit")
    commands = parser.add_subparsers(dest="command", required=True, parser_class=_Parser)
    scan_command = commands.add_parser(
        "scan",
        help="scan one or more skill directories",
        description="Scan skill directories with offline static analysis. LLM review stays off unless --llm is passed.",
    )
    scan_command.add_argument("paths", nargs="*", help="skill directories or SKILL.md files")
    scan_command.add_argument("--llm", metavar="PROVIDER:MODEL", help="optional tool-free reader, for example ollama:qwen2.5:7b")
    scan_command.add_argument("--no-llm", action="store_true", help="keep the reader off; this is already the default unless --llm is passed")
    scan_command.add_argument("--llm-base-url", help="override the provider base URL")
    scan_command.add_argument("--llm-key-env", help="environment variable that holds the API key")
    scan_command.add_argument("--detonate", action="store_true", help="request deferred Docker detonation; currently fails closed")
    scan_command.add_argument("--full", action="store_true", help="continue later stages after a blocking static finding")
    scan_command.add_argument("--yes", action="store_true", help="skip the model-call confirmation prompt")
    scan_command.add_argument("--installed", action="store_true", help="also scan skills under config discovery.roots")
    scan_command.add_argument("--config", metavar="PATH", help="read this config file instead of the user config")
    scan_command.add_argument("--rules", action="append", default=[], metavar="PATH", help="additional Semgrep config; may be repeated")
    scan_command.add_argument("--out", metavar="PATH", help="write the JSON scan report to this file")
    scan_command.add_argument("--timeout", metavar="SECONDS", help="override scan.timeout_seconds")
    scan_command.add_argument("--format", choices=("text", "json"), default="text", help="stdout format (default: text)")
    scan_command.add_argument("--no-history", action="store_true", help="do not append this scan to local history")
    commands.add_parser(
        "init",
        help="write a default user config file",
        description="Create the user config file if it does not already exist. Never writes into a skill directory.",
    )
    doctor_command = commands.add_parser(
        "doctor",
        help="check Semgrep, bundled self-tests, and config",
        description="Verify the local install. Docker detonation is deferred; --docker reports that limitation and exits 1.",
    )
    doctor_command.add_argument("--llm", nargs="?", const="__flag__", metavar="PROVIDER:MODEL", help="also make one reader call; omit the value to use [llm] from config")
    doctor_command.add_argument("--llm-base-url", help="override the provider base URL")
    doctor_command.add_argument("--llm-key-env", help="environment variable that holds the API key")
    doctor_command.add_argument("--docker", action="store_true", help="report that Docker detonation is deferred and unavailable")
    history_command = commands.add_parser("history", help="list recent scan history")
    history_command.add_argument("--limit", type=int, default=20, help="maximum rows to print (default: 20)")
    history_command.add_argument("--verify", action="store_true", help="verify the history hash chain")
    show_command = commands.add_parser("show", help="show one stored scan")
    show_command.add_argument("run_id", help="history run id")
    approve_command = commands.add_parser("approve", help="approve findings for an exact content hash")
    approve_command.add_argument("run_id", help="history run id")
    approve_command.add_argument("--reason", required=True, help="why this exact skill content is accepted")
    approve_command.add_argument("--accept", action="append", default=[], metavar="RULE", help="finding rule id to accept; may be repeated")
    approvals_command = commands.add_parser("approvals", help="list or revoke stored approvals")
    approvals = approvals_command.add_subparsers(dest="approvals_command", required=True, parser_class=_Parser)
    approvals.add_parser("list", help="list stored approvals")
    revoke_command = approvals.add_parser("revoke", help="revoke one approval")
    revoke_command.add_argument("approval_id", help="approval id")
    diff_command = commands.add_parser(
        "diff",
        help="compare two local skill directories",
        description="Compare a previous skill directory with a candidate directory. Does not execute skill code.",
    )
    diff_command.add_argument("previous", help="previous skill directory")
    diff_command.add_argument("candidate", help="candidate skill directory")
    diff_command.add_argument("--format", choices=("text", "markdown", "json"), default="text", help="stdout format (default: text)")
    diff_command.add_argument("--no-static", action="store_true", help="skip Semgrep and compare instructions, files, and references only")
    diff_command.add_argument("--fail-on", choices=("none", "incomplete", "review_required"), default="incomplete", help="when to exit nonzero (default: incomplete)")
    diff_command.add_argument("--out", metavar="PATH", help="write the rendered report to this file")
    review_command = commands.add_parser(
        "review",
        help="review skill changes between Git revisions",
        description="Compare skills between Git revisions using read-only Git plumbing. Does not check out or execute skill scripts.",
    )
    review_command.add_argument("--base", required=True, metavar="REV", help="base Git revision")
    review_command.add_argument("--head", default="HEAD", metavar="REV", help="head Git revision (default: HEAD)")
    review_command.add_argument("--repo", default=".", metavar="PATH", help="Git repository path (default: current directory)")
    review_command.add_argument("--explicit-base", action="store_true", help="compare against --base directly instead of the merge base")
    review_command.add_argument("--working-tree", action="store_true", help="compare --base to the working tree")
    review_command.add_argument("--format", choices=("text", "markdown", "json"), default="text", help="stdout format (default: text)")
    review_command.add_argument("--no-static", action="store_true", help="skip Semgrep and compare instructions, files, and references only")
    review_command.add_argument("--fail-on", choices=("none", "incomplete", "review_required"), default="incomplete", help="when to exit nonzero (default: incomplete)")
    review_command.add_argument("--out", metavar="PATH", help="write the rendered report to this file")
    return parser


def _diff_command(args: argparse.Namespace) -> int:
    previous = Path(args.previous)
    candidate = Path(args.candidate)
    if not previous.is_dir() or not candidate.is_dir():
        raise _Usage("diff requires two existing skill directories: previous and candidate")
    summary = diff_local_packages(previous, candidate, run_static=not args.no_static)
    return _emit_review(summary, args.format, args.fail_on, args.out)


def _review_command(args: argparse.Namespace) -> int:
    try:
        summary = review_git_repo(
            Path(args.repo),
            base=args.base,
            head=args.head,
            use_merge_base=not args.explicit_base,
            working_tree=args.working_tree,
            run_static=not args.no_static,
        )
    except GitReviewError as exc:
        print(f"skill-warden: {exc}", file=sys.stderr)
        return 2
    return _emit_review(summary, args.format, args.fail_on, args.out)


def _emit_review(
    summary: object,
    fmt: str,
    fail_on: Literal["none", "incomplete", "review_required"],
    out: str | None,
) -> int:
    from skill_warden.git_review import ReviewSummary

    assert isinstance(summary, ReviewSummary)
    secrets = _secrets()
    if fmt == "json":
        rendered = render_review_json(summary, secrets=secrets)
    elif fmt == "markdown":
        rendered = render_review_markdown(summary, secrets=secrets)
    else:
        rendered = render_review_text(summary, secrets=secrets)
    safe = guarded_render(rendered, secrets)
    if out:
        Path(out).write_text(safe, encoding="utf-8")
    sys.stdout.write(safe)
    return review_exit_code(summary, fail_on=fail_on)


def _doctor_reader(args: argparse.Namespace) -> SkillReader | None:
    if not args.llm:
        return None
    if args.llm != "__flag__":
        return build_reader(args.llm, args.llm_base_url, args.llm_key_env)
    config = load_config()
    if config.llm is None:
        raise _Usage("[llm] is not configured")
    chosen = config.llm
    return build_reader(
        f"{chosen.provider}:{chosen.model}",
        args.llm_base_url or chosen.base_url,
        args.llm_key_env or chosen.api_key_env,
    )


def _history_command(limit: int, check: bool) -> int:
    if check:
        problems = verify()
        if problems:
            print("history: chain mismatch", file=sys.stderr)
            return 1
        print("history: chain ok")
    for item in list_runs(limit):
        print(f"{item.run_id} {item.decision} {item.reason} {item.skill_name}")
    return 0


def _show(run_id: str) -> int:
    stored = get_run(run_id)
    if stored is None:
        print("skill-warden: run not found", file=sys.stderr)
        return 2
    print(f"{stored.decision} {stored.reason} {stored.detail}".rstrip())
    for finding in stored.findings:
        print(f"{finding.source.value} {finding.rule_id} {finding.severity.value}")
    return 0


def _approve(run_id: str, reason: str, accepted: list[str], confirm: Confirm | None) -> int:
    if not reason.strip():
        raise _Usage("--reason is required")
    stored = get_run(run_id)
    if stored is None or stored.content_sha256 is None:
        print("skill-warden: run not found", file=sys.stderr)
        return 2
    errors = [item for item in stored.findings if item.severity is Severity.ERROR]
    if errors:
        names = ", ".join(item.rule_id for item in errors)
        print(f"skill-warden: error findings are not accepted: {names}", file=sys.stderr)
        return 2
    notable = [
        item.rule_id
        for item in stored.findings
        if item.severity in {Severity.MEDIUM, Severity.HIGH, Severity.CRITICAL}
    ]
    chosen = list(accepted) if accepted else [
        rule for rule in notable if not _special(rule)
    ]
    if any(_named(rule, "honeytoken") for rule in notable) and not any(
        _named(rule, "honeytoken") for rule in accepted
    ):
        print("skill-warden: honeytoken needs --accept honeytoken", file=sys.stderr)
        return 2
    for rule in _SENT:
        if any(_named(item, rule) for item in notable) and not any(_named(item, rule) for item in chosen):
            print(f"skill-warden: {rule} needs --accept {rule}", file=sys.stderr)
            return 2
    if any(_named(rule, sent) for rule in chosen for sent in _SENT) and not _confirmed(stored, confirm):
        print("skill-warden: confirmation required", file=sys.stderr)
        return 2
    if not chosen:
        print("skill-warden: nothing to accept", file=sys.stderr)
        return 2
    approval = new_approval(stored.content_sha256, frozenset(chosen), reason.strip(), UUID(stored.run_id))
    ApprovalStore.user().add(approval, __version__)
    print(f"approved {approval.id}")
    for rule in sorted(chosen):
        print(rule)
    return 0


def _approvals_command(command: str, approval_id: str) -> int:
    store = ApprovalStore.user()
    if command == "list":
        for item in store.load():
            rules = ",".join(sorted(item.accepted))
            print(f"{item.id} {item.content_sha256} {item.approved_at} {rules} {item.reason}")
        return 0
    if not store.revoke(approval_id):
        print("skill-warden: approval not found", file=sys.stderr)
        return 2
    print(f"revoked {approval_id}")
    return 0


def _special(rule: str) -> bool:
    return _named(rule, "honeytoken") or any(_named(rule, item) for item in _SENT)


def _named(rule: str, name: str) -> bool:
    return rule == name or rule.endswith((f".{name}", name))


def _confirmed(stored: object, confirm: Confirm | None) -> bool:
    findings = getattr(stored, "findings", ())
    lines = [
        f"{item.rule_id} {item.file} {item.excerpt}"
        for item in findings
        if any(_named(item.rule_id, rule) for rule in _SENT)
    ]
    prompt = "\n".join(lines)
    if confirm is not None:
        return confirm(prompt)
    if not sys.stdin.isatty():
        return False
    print(prompt, file=sys.stderr)
    return input("Type approve to continue: ").strip() == "approve"


def _init() -> int:
    path = config_file()
    if path.exists():
        print(f"config: {path}", file=sys.stderr)
        return 0
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(template(), encoding="utf-8")
    print(f"wrote {path}", file=sys.stderr)
    return 0


def _skill_paths(items: Sequence[str], config: object, *, installed: bool) -> list[Path]:
    if not items and not installed:
        raise _Usage("a skill path is required; pass a directory that contains SKILL.md, or use --installed")
    paths: list[Path] = []
    for item in items:
        try:
            found = discover(Path(item))
        except NoSkillError:
            raise _Usage(f"no SKILL.md found in {item}") from None
        paths.extend(discovered.path for discovered in found)
    if installed:
        roots = getattr(getattr(config, "discovery", None), "roots", ())
        for root in roots:
            candidate = Path(root).expanduser()
            if not candidate.exists():
                continue
            try:
                found = discover(candidate)
            except NoSkillError:
                continue
            paths.extend(discovered.path for discovered in found)
    if not paths:
        raise _Usage("no SKILL.md found in the requested paths or discovery roots")
    return paths


def _preflight(
    skills: int,
    calls: int,
    reader: object | None,
    detonate: bool,
    limit: int,
    yes: bool,
    confirm: Confirm | None,
) -> bool:
    hosted = _hosted(reader)
    parts = [f"scan: {skills} skills", f"up to {calls} model calls"]
    if reader is not None:
        parts.append("hosted" if hosted else "local")
    if detonate:
        parts.append("detonation on")
    print(", ".join(parts), file=sys.stderr)
    if calls <= limit:
        return False
    if yes:
        return False
    if confirm is not None:
        return not confirm("model calls")
    if not sys.stdin.isatty():
        print("skill-warden: confirmation required", file=sys.stderr)
        return True
    answer = input("Proceed? [y/N] ")
    return answer.strip().lower() not in {"y", "yes"}


def _hosted(reader: object | None) -> bool:
    client = getattr(reader, "_client", None)
    http = getattr(client, "_client", None)
    base = str(getattr(http, "base_url", ""))
    if "localhost" in base or "127.0.0.1" in base:
        return False
    return reader is not None


def _render(fmt: str, paths: Sequence[Path], reports: Sequence[Report]) -> str:
    if fmt == "json":
        return json.dumps(_envelope(paths, reports), indent=2) + "\n"
    lines = []
    show_path = len(paths) > 1
    for path, report in zip(paths, reports, strict=True):
        verdict = report.verdict
        if verdict.reason == "approved" and verdict.approval is not None:
            text = f"ALLOW (approved {verdict.approval.approved_at}: {verdict.approval.reason})"
            if verdict.detail:
                text = f"{text} {verdict.detail}"
        else:
            parts = [verdict.decision, verdict.reason]
            if verdict.detail:
                parts.append(verdict.detail)
            text = " ".join(parts)
        if show_path:
            text = f"{text} {path}"
        lines.append(text)
    return "\n".join(lines) + "\n"


def _envelope(paths: Sequence[Path], reports: Sequence[Report]) -> dict[str, object]:
    counts = {"BLOCK": 0, "ASK": 0, "ALLOW": 0}
    for report in reports:
        counts[report.verdict.decision] += 1
    worst = next(decision for decision in ("BLOCK", "ASK", "ALLOW") if counts[decision])
    return {
        "schema": "skill-warden/scan@1",
        "tool": {
            "name": "skill-warden",
            "version": __version__,
            "semgrep": _semgrep_version(),
            "rules_sha256": rules_sha256(),
        },
        "summary": {"skills": len(reports), "worst": worst, "counts": counts},
        "reports": [_report_body(path, report) for path, report in zip(paths, reports, strict=True)],
    }


def _report_body(path: Path, report: Report) -> dict[str, object]:
    skill: dict[str, object] = {"path": str(path)}
    if report.skill is not None:
        skill["name"] = report.skill.name
        skill["content_sha256"] = report.skill.content_sha256
        skill["hash_version"] = report.skill.hash_version
    approval = None
    if report.verdict.approval is not None:
        item = report.verdict.approval
        approval = {
            "id": item.id,
            "approved_at": item.approved_at,
            "reason": item.reason,
            "accepted": sorted(item.accepted),
        }
    return {
        "run_id": None if report.outcome is None else str(report.outcome.run_id),
        "skill": skill,
        "coverage": _coverage(report),
        "verdict": {
            "decision": report.verdict.decision,
            "reason": report.verdict.reason,
            "detail": report.verdict.detail,
            "approval": approval,
        },
        "findings": [finding.to_row() for finding in report.findings],
        "timings_ms": dict(report.timings_ms),
    }


def _coverage(report: Report) -> dict[str, dict[str, str]]:
    by_stage: dict[str, str] = {item.stage: item.status for item in report.coverage}
    requested = set(report.outcome.stages_requested) if report.outcome is not None else set()
    body: dict[str, dict[str, str]] = {}
    for stage, absent in (("static", "skipped"), ("reader", "off"), ("detonation", "not_requested")):
        status = by_stage.get(stage, absent)
        if status == "skipped" and stage == "reader" and "reader" not in requested:
            status = "off"
        if status == "skipped" and stage == "detonation" and "detonation" not in requested:
            status = "not_requested"
        body[stage] = {"status": status}
    return body


def _semgrep_version() -> str:
    binary = resolve_binary(None, Path(sys.executable), shutil.which)
    if binary is None:
        return "unknown"
    completed = subprocess.run(
        [os.fspath(binary), "--version"],
        check=False,
        capture_output=True,
        text=True,
        timeout=20,
    )
    lines = [line.strip() for line in completed.stdout.splitlines() if line.strip()]
    return lines[-1] if lines else "unknown"


def _exit_code(reports: Sequence[Report]) -> int:
    return max(_EXIT[report.verdict.decision] for report in reports)


def _secrets() -> list[str]:
    found = [
        value
        for name, value in os.environ.items()
        if any(part in name.upper() for part in _SECRET_PARTS) and value
    ]
    return sorted(found, key=len, reverse=True)


if __name__ == "__main__":
    raise SystemExit(main())
