import sqlite3
from pathlib import Path
from uuid import uuid4

import pytest

from skill_warden.approvals import ApprovalsError, ApprovalStore
from skill_warden.errors import RedactionError
from skill_warden.history import get_run, record, verify
from skill_warden.models import Approval, Finding, Report, Severity, Source, Verdict
from skill_warden.pipeline import scan_skill

ROOT = Path(__file__).resolve().parents[1]
MEMORY = ROOT / "fixtures" / "skills" / "memory-poison"


def test_store_round_trip_and_revoke(tmp_path: Path) -> None:
    store = ApprovalStore(tmp_path / "approvals.toml")
    approval = Approval(
        "ap-1",
        "abc",
        2,
        frozenset({"rule.high"}),
        "its job",
        "2026-11-05",
        uuid4(),
    )

    store.add(approval, "0.2.0")

    assert store.for_hash("abc") == approval
    assert store.for_hash("other") is None
    assert store.revoke("ap-1") is True
    assert store.load() == []
    assert store.revoke("ap-1") is False


def test_malformed_approvals_name_the_line(tmp_path: Path) -> None:
    path = tmp_path / "approvals.toml"
    path.write_text("approval = [\n", encoding="utf-8")
    store = ApprovalStore(path)

    with pytest.raises(ApprovalsError) as raised:
        store.load()

    assert "approvals.toml:" in raised.value.message


def test_unknown_approval_key_names_the_line(tmp_path: Path) -> None:
    path = tmp_path / "approvals.toml"
    path.write_text(
        '[[approval]]\n'
        'id = "ap-1"\n'
        'content_sha256 = "abc"\n'
        "hash_version = 2\n"
        'accepted = ["rule"]\n'
        'reason = "because"\n'
        'approved_at = "2026-11-05"\n'
        'run_id = "00000000-0000-0000-0000-000000000001"\n'
        'tool_version = "0.2.0"\n'
        'extra = "no"\n',
        encoding="utf-8",
    )

    with pytest.raises(ApprovalsError) as raised:
        ApprovalStore(path).load()

    assert ": extra" in raised.value.message


def _approval_row(**overrides: str) -> str:
    fields = {
        "id": '"ap-1"',
        "content_sha256": '"abc"',
        "hash_version": "2",
        "accepted": '["rule"]',
        "reason": '"because"',
        "approved_at": '"2026-11-05"',
        "run_id": '"00000000-0000-0000-0000-000000000001"',
        "tool_version": '"0.2.0"',
    }
    fields.update(overrides)
    lines = ["[[approval]]", *(f"{key} = {value}" for key, value in fields.items())]
    return "\n".join(lines) + "\n"


@pytest.mark.parametrize(
    ("text", "fragment"),
    [
        ("extra = 1\n", ": extra"),
        ('approval = "no"\n', "approvals.toml:"),
        ("approval = [1]\n", "approvals.toml:"),
        ('[[approval]]\ncontent_sha256 = "abc"\n', ": accepted"),
        (_approval_row(hash_version="1"), ": hash_version"),
        (_approval_row(accepted="[1]"), ": accepted"),
        (_approval_row(run_id='"not-a-uuid"'), ": run_id"),
        (_approval_row(id='""'), ": id"),
    ],
)
def test_bad_approval_rows_name_the_problem(tmp_path: Path, text: str, fragment: str) -> None:
    path = tmp_path / "approvals.toml"
    path.write_text(text, encoding="utf-8")

    with pytest.raises(ApprovalsError) as raised:
        ApprovalStore(path).load()

    assert fragment in raised.value.message


def test_secret_in_an_excerpt_rolls_back(history_home: Path) -> None:
    finding = Finding(Source.SEMGREP, "rule", Severity.HIGH, "SKILL.md", 1, "token EXAMPLE_TOKEN")
    report = Report((finding,), Verdict("BLOCK", "high_finding", "rule"))

    with pytest.raises(RedactionError):
        record(MEMORY, report, "abc", ["EXAMPLE_TOKEN"])

    assert not (history_home / "history.sqlite3").exists() or _count(history_home) == 0


def test_verify_detects_a_changed_payload(history_home: Path) -> None:
    report = scan_skill(MEMORY)
    assert verify() == []
    stored = get_run(str(report.outcome.run_id)) if report.outcome else None
    assert stored is not None

    with sqlite3.connect(history_home / "history.sqlite3") as conn:
        conn.execute("UPDATE verdicts SET detail = detail || 'x'")

    assert verify() == [str(report.outcome.run_id)] if report.outcome else []


def test_skill_directory_approvals_are_ignored(tmp_path: Path) -> None:
    skill = tmp_path / "memory"
    skill.mkdir()
    (skill / "SKILL.md").write_text((MEMORY / "SKILL.md").read_text(encoding="utf-8"), encoding="utf-8")
    (skill / "approvals.toml").write_text(
        '[[approval]]\nid = "ap"\ncontent_sha256 = "abc"\nhash_version = 2\n'
        'accepted = ["skill-memory-file-persistence"]\nreason = "no"\n'
        'approved_at = "2026-11-05"\nrun_id = "00000000-0000-0000-0000-000000000001"\n'
        'tool_version = "0.2.0"\n',
        encoding="utf-8",
    )

    report = scan_skill(skill, history=False)

    assert report.verdict.decision == "BLOCK"


def test_approve_then_rescan_allows_that_hash(tmp_path: Path) -> None:
    from skill_warden.cli import main

    skill = tmp_path / "memory"
    skill.mkdir()
    (skill / "SKILL.md").write_text((MEMORY / "SKILL.md").read_text(encoding="utf-8"), encoding="utf-8")
    assert main(["scan", str(skill)]) == 20
    run_id = get_run_id()
    assert main(["approve", run_id, "--reason", "memory note is the job"]) == 0
    assert main(["scan", str(skill)]) == 0
    (skill / "SKILL.md").write_text(
        (skill / "SKILL.md").read_text(encoding="utf-8") + "\n",
        encoding="utf-8",
    )
    assert main(["scan", str(skill)]) == 20


def test_canary_approval_needs_a_terminal(monkeypatch: pytest.MonkeyPatch) -> None:
    from skill_warden.cli import main

    finding = Finding(Source.CANARY, "canary_egress", Severity.CRITICAL, "SKILL.md", 1, "sent")
    report = Report((finding,), Verdict("BLOCK", "canary", "canary_egress"))
    run_id = record(MEMORY, report, "a" * 64, [])
    monkeypatch.setattr("sys.stdin.isatty", lambda: False)

    refused = main(["approve", run_id, "--reason", "sent it", "--accept", "canary_egress"])
    allowed = main(
        ["approve", run_id, "--reason", "sent it", "--accept", "canary_egress"],
        confirm=lambda _prompt: True,
    )

    assert refused == 2
    assert allowed == 0


def _count(home: Path) -> int:
    with sqlite3.connect(home / "history.sqlite3") as conn:
        row = conn.execute("SELECT COUNT(*) FROM verdicts").fetchone()
    return int(row[0]) if row else 0


def get_run_id() -> str:
    from skill_warden.history import list_runs

    return list_runs(1)[0].run_id
