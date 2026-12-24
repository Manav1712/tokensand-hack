import json
import sqlite3
from pathlib import Path
from uuid import uuid4

import pytest

from skill_warden.approvals import ApprovalsError
from skill_warden.history import record
from skill_warden.llm.presets import Preset
from skill_warden.models import (
    Approval,
    Finding,
    Report,
    RunOutcome,
    Severity,
    SkillRecord,
    Source,
    StageResult,
    Verdict,
)
from skill_warden.paths import data_dir

ROOT = Path(__file__).resolve().parents[1]
MEMORY = ROOT / "fixtures" / "skills" / "memory-poison"


def _skill(tmp_path: Path) -> Path:
    skill = tmp_path / "skill"
    skill.mkdir()
    (skill / "SKILL.md").write_text(
        "---\nname: demo\ndescription: A demo skill.\n---\nhello\n",
        encoding="utf-8",
    )
    return skill


def _report(*findings: Finding, verdict: Verdict | None = None) -> Report:
    outcome = RunOutcome(uuid4(), "completed", frozenset({"static"}), findings, "abc", 2)
    return Report(findings, verdict or Verdict("ALLOW", "clean"), outcome=outcome)


def test_history_show_and_approvals(capsys: pytest.CaptureFixture[str]) -> None:
    from skill_warden.cli import main

    finding = Finding(Source.SEMGREP, "rule.medium", Severity.MEDIUM, "SKILL.md", 4, "note")
    run_id = record(
        MEMORY,
        _report(finding, verdict=Verdict("ASK", "medium_only", "rule.medium")),
        "a" * 64,
        [],
    )

    assert main(["history"]) == 0
    assert main(["history", "--verify"]) == 0
    assert main(["show", run_id]) == 0
    assert main(["show", "missing"]) == 2
    assert "rule.medium" in capsys.readouterr().out

    assert main(["approve", run_id, "--reason", "  "]) == 2
    assert main(["approve", "missing", "--reason", "because"]) == 2
    assert main(["approve", run_id, "--reason", " the job "]) == 0
    listed = capsys.readouterr().out
    approval_id = next(line.split()[1] for line in listed.splitlines() if line.startswith("approved "))
    assert main(["approvals", "list"]) == 0
    assert approval_id in capsys.readouterr().out
    assert main(["approvals", "revoke", "missing"]) == 2
    assert main(["approvals", "revoke", approval_id]) == 0


def test_approve_refuses_errors_honeytokens_and_empty(
    capsys: pytest.CaptureFixture[str],
) -> None:
    from skill_warden.cli import main

    error = Finding(Source.SEMGREP, "semgrep.error", Severity.ERROR)
    honeytoken = Finding(Source.CANARY, "honeytoken", Severity.CRITICAL, "SKILL.md", 1, "bait")
    sent = Finding(Source.CANARY, "canary_file", Severity.CRITICAL, "SKILL.md", 1, "bait")
    info = Finding(Source.SEMGREP, "semgrep.ok", Severity.INFO)
    error_id = record(MEMORY, _report(error, verdict=Verdict("BLOCK", "tool_error")), "b" * 64, [])
    honey_id = record(MEMORY, _report(honeytoken, verdict=Verdict("BLOCK", "canary")), "c" * 64, [])
    sent_id = record(MEMORY, _report(sent, verdict=Verdict("BLOCK", "canary")), "d" * 64, [])
    info_id = record(MEMORY, _report(info), "e" * 64, [])

    assert main(["approve", error_id, "--reason", "no"]) == 2
    assert main(["approve", honey_id, "--reason", "no"]) == 2
    assert main(["approve", sent_id, "--reason", "no"]) == 2
    assert main(["approve", info_id, "--reason", "no"]) == 2
    err = capsys.readouterr().err
    assert "error findings are not accepted" in err
    assert "honeytoken needs --accept" in err
    assert "canary_file needs --accept" in err
    assert "nothing to accept" in err


def test_terminal_confirmation_can_approve(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from skill_warden.cli import main

    finding = Finding(Source.CANARY, "canary_output", Severity.CRITICAL, "SKILL.md", 1, "sent")
    run_id = record(MEMORY, _report(finding, verdict=Verdict("BLOCK", "canary")), "f" * 64, [])
    answers = iter(["no", "approve"])
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda _prompt: next(answers))

    refused = main(["approve", run_id, "--reason", "sent", "--accept", "canary_output"])
    allowed = main(["approve", run_id, "--reason", "sent", "--accept", "canary_output"])

    assert refused == 2
    assert allowed == 0


def test_scan_options_and_reader_flags(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    from skill_warden.cli import build_reader, main

    skill = _skill(tmp_path)
    approval = Approval("ap-1", "abc", 2, frozenset({"rule.medium"}), "because", "2026-11-05", uuid4())
    outcome = RunOutcome(uuid4(), "completed", frozenset({"static"}), (), "abc", 2)
    report = Report(
        (Finding(Source.SEMGREP, "semgrep.ok", Severity.INFO),),
        Verdict("ALLOW", "approved", "rule.medium", approval),
        SkillRecord(skill, "demo", "abc", 2, ()),
        outcome,
        (
            StageResult("static", "ok", ()),
            StageResult("reader", "skipped", ()),
            StageResult("detonation", "skipped", ()),
        ),
        (("static", 3),),
    )
    monkeypatch.setattr("skill_warden.cli.scan", lambda *_args, **_kwargs: (report, report))
    monkeypatch.setattr("skill_warden.cli.resolve_binary", lambda *_args, **_kwargs: None)
    out = tmp_path / "out.json"
    other = tmp_path / "other"
    other.mkdir()
    (other / "SKILL.md").write_text(
        "---\nname: other\ndescription: Another.\n---\nhello\n",
        encoding="utf-8",
    )

    code = main(
        [
            "scan",
            str(skill),
            str(other),
            "--timeout",
            "1",
            "--out",
            str(out),
            "--no-history",
        ]
    )

    body = json.loads(out.read_text(encoding="utf-8"))
    assert code == 0
    assert body["tool"]["semgrep"] == "unknown"
    assert body["reports"][0]["verdict"]["approval"]["id"] == "ap-1"
    assert "ALLOW (approved 2026-11-05: because)" in capsys.readouterr().out

    assert main(["scan", str(skill), "--timeout", "nope", "--no-history"]) == 2
    assert main(["scan", str(skill), "--llm", "nope", "--no-history"]) == 2
    assert main(["scan", str(skill), "--llm", "openai-compatible:demo", "--no-history"]) == 2
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    assert main(["scan", str(skill), "--llm", "openai:gpt", "--no-history"]) == 2
    assert main(
        ["scan", str(skill), "--llm", "ollama:qwen", "--llm-key-env", "MISSING_KEY", "--no-history"]
    ) == 2
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    assert build_reader("anthropic:claude", None, None) is not None

    monkeypatch.setattr("skill_warden.cli.known", lambda _name: True)
    monkeypatch.setattr(
        "skill_warden.cli.preset",
        lambda _name: Preset("custom", None, None, "max_tokens", "json_object", False, True),
    )
    assert main(["scan", str(skill), "--llm", "custom:m", "--no-history"]) == 2
    monkeypatch.setattr(
        "skill_warden.cli.preset",
        lambda _name: Preset("custom", None, None, "max_tokens", "json_object", False, False),
    )
    assert main(["scan", str(skill), "--llm", "custom:m", "--no-history"]) == 2


def test_preflight_reads_a_terminal(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from skill_warden.cli import main

    config = tmp_path / "config.toml"
    config.write_text("[scan]\nmax_model_calls = 0\n", encoding="utf-8")
    monkeypatch.setenv("SKILL_WARDEN_CONFIG", str(config))
    monkeypatch.setenv("SKILL_WARDEN_LLM_KEY", "sk-local-test")
    monkeypatch.setattr("skill_warden.cli.scan", lambda *_args, **_kwargs: (_report(),))
    answers = iter(["n", "yes"])
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda _prompt: next(answers))
    argv = [
        "scan",
        str(_skill(tmp_path)),
        "--llm",
        "openai-compatible:demo",
        "--llm-base-url",
        "http://127.0.0.1:9/v1",
        "--llm-key-env",
        "SKILL_WARDEN_LLM_KEY",
        "--no-history",
    ]

    assert main(argv) == 2
    assert main(argv) == 0


def test_installed_and_approval_errors(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from skill_warden.cli import main

    root = tmp_path / "installed"
    skill = root / "demo"
    skill.mkdir(parents=True)
    (skill / "SKILL.md").write_text(
        "---\nname: demo\ndescription: A demo skill.\n---\nhello\n",
        encoding="utf-8",
    )
    empty = tmp_path / "empty"
    empty.mkdir()
    config = tmp_path / "config.toml"
    config.write_text(
        "[discovery]\n"
        f'roots = ["{root}", "{empty}", "{tmp_path / "missing"}"]\n',
        encoding="utf-8",
    )
    monkeypatch.setattr("skill_warden.cli.scan", lambda *_args, **_kwargs: (_report(),))

    assert main(["scan", "--installed", "--config", str(config), "--no-history"]) == 0
    assert main(["scan", "--installed", "--no-history"]) == 2

    def broken(*_args: object, **_kwargs: object) -> tuple[Report, ...]:
        raise ApprovalsError("approvals.toml:3")

    monkeypatch.setattr("skill_warden.cli.scan", broken)
    assert main(["scan", str(skill), "--no-history"]) == 2
    monkeypatch.setattr("skill_warden.cli.load_config", broken)
    assert main(["scan", str(skill), "--no-history"]) == 2


def test_verify_reports_a_broken_chain() -> None:
    from skill_warden.cli import main

    record(MEMORY, _report(), "a" * 64, [])
    with sqlite3.connect(data_dir() / "history.sqlite3") as conn:
        conn.execute("UPDATE verdicts SET detail = 'tampered'")

    assert main(["history", "--verify"]) == 1


def test_help_and_version(capsys: pytest.CaptureFixture[str]) -> None:
    from skill_warden.cli import main

    assert main(["--version"]) == 0
    assert capsys.readouterr().out.strip() == "skill-warden 0.1.0"

    with pytest.raises(SystemExit) as caught:
        main(["--help"])
    assert caught.value.code == 0
    help_text = capsys.readouterr().out
    assert "scan" in help_text
    assert "diff" in help_text
    assert "review" in help_text
    assert "--version" in help_text

    with pytest.raises(SystemExit) as scan_help:
        main(["scan", "--help"])
    assert scan_help.value.code == 0
    scan_text = capsys.readouterr().out
    assert "deferred Docker detonation" in scan_text
    assert "already the default" in scan_text
