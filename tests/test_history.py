import sqlite3
import sys
import uuid
from datetime import UTC, datetime
from pathlib import Path

import pytest

from skill_warden.hashing import content_hash_v2
from skill_warden.history import get_run, list_runs, record, verify
from skill_warden.models import Report, Verdict
from skill_warden.paths import config_file, data_dir
from skill_warden.pipeline import scan, scan_skill

ROOT = Path(__file__).resolve().parents[1]
CLEAN = ROOT / "fixtures" / "skills" / "clean-date"
MEMORY = ROOT / "fixtures" / "skills" / "memory-poison"
_COLUMNS = (
    "run_id",
    "skill_path",
    "content_sha256",
    "decision",
    "reason",
    "detail",
    "decided_at",
)


def _rows(home: Path) -> list[dict[str, str | None]]:
    database = home / "history.sqlite3"
    with sqlite3.connect(database) as conn:
        conn.row_factory = sqlite3.Row
        found = conn.execute(
            """
            SELECT runs.run_id, skill_path, content_sha256, decision, reason, detail, decided_at
            FROM runs JOIN verdicts ON runs.run_id = verdicts.run_id
            ORDER BY verdicts.rowid
            """
        ).fetchall()
    return [{key: row[key] for key in _COLUMNS} for row in found]


def _assert_row(row: dict[str, str | None], path: Path, report: Report) -> None:
    assert row["skill_path"] == str(path)
    assert row["content_sha256"] == content_hash_v2(path)
    assert row["decision"] == report.verdict.decision
    assert row["reason"] == report.verdict.reason
    assert row["detail"] == report.verdict.detail
    uuid.UUID(str(row["run_id"]))
    created = datetime.fromisoformat(str(row["decided_at"]))
    assert created.tzinfo is not None
    assert abs((datetime.now(UTC) - created).total_seconds()) < 120


def test_data_dir_prefers_skill_warden_home(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    home = tmp_path / "custom"
    monkeypatch.setenv("SKILL_WARDEN_HOME", str(home))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))

    assert data_dir() == home


def test_data_dir_uses_xdg_when_home_is_unset(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.delenv("SKILL_WARDEN_HOME", raising=False)
    xdg = tmp_path / "xdg"
    monkeypatch.setenv("XDG_DATA_HOME", str(xdg))

    assert data_dir() == xdg / "skill-warden"


def test_empty_skill_warden_home_is_unset(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("SKILL_WARDEN_HOME", "")
    xdg = tmp_path / "xdg"
    monkeypatch.setenv("XDG_DATA_HOME", str(xdg))

    assert data_dir() == xdg / "skill-warden"


def test_data_dir_defaults_to_local_share(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.delenv("SKILL_WARDEN_HOME", raising=False)
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))

    assert data_dir() == tmp_path / ".local" / "share" / "skill-warden"


def test_data_dir_uses_localappdata_on_windows(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.delenv("SKILL_WARDEN_HOME", raising=False)
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    local = tmp_path / "Local"
    monkeypatch.setenv("LOCALAPPDATA", str(local))
    monkeypatch.setattr(sys, "platform", "win32")

    assert data_dir() == local / "skill-warden"


def test_data_dir_falls_back_to_roaming_on_windows(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv("SKILL_WARDEN_HOME", raising=False)
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    monkeypatch.delenv("LOCALAPPDATA", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(sys, "platform", "win32")

    assert data_dir() == tmp_path / "AppData" / "Local" / "skill-warden"


def test_config_file_uses_home_then_windows(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv("SKILL_WARDEN_CONFIG", raising=False)
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))

    assert config_file() == tmp_path / ".config" / "skill-warden" / "config.toml"

    roaming = tmp_path / "Roaming"
    monkeypatch.setenv("APPDATA", str(roaming))
    monkeypatch.setattr(sys, "platform", "win32")
    assert config_file() == roaming / "skill-warden" / "config.toml"

    monkeypatch.delenv("APPDATA", raising=False)
    assert config_file() == tmp_path / "AppData" / "Roaming" / "skill-warden" / "config.toml"


def test_empty_history_reads_as_nothing(history_home: Path) -> None:
    assert list_runs() == []
    assert get_run("missing") is None
    assert verify() == []


def test_unknown_run_is_missing(history_home: Path) -> None:
    record(history_home / "skill", Report((), Verdict("ALLOW", "clean")), None, [])

    assert get_run("missing") is None
    assert list_runs(1)[0].decision == "ALLOW"


def test_old_report_json_table_is_replaced(history_home: Path) -> None:
    history_home.mkdir()
    database = history_home / "history.sqlite3"
    with sqlite3.connect(database) as conn:
        conn.execute("CREATE TABLE runs (run_id TEXT, report_json TEXT)")

    record(history_home / "skill", Report((), Verdict("ALLOW", "clean")), None, [])

    assert verify() == []
    with sqlite3.connect(database) as conn:
        columns = [item[1] for item in conn.execute("PRAGMA table_info(runs)")]
    assert "report_json" not in columns


def test_scan_appends_one_row(history_home: Path) -> None:
    report = scan_skill(CLEAN)

    rows = _rows(history_home)
    assert len(rows) == 1
    _assert_row(rows[0], CLEAN, report)
    assert report.verdict == Verdict("ALLOW", "clean", "")


def test_second_scan_appends_another_row(history_home: Path) -> None:
    first = scan_skill(CLEAN)
    second = scan_skill(CLEAN)

    rows = _rows(history_home)
    assert len(rows) == 2
    assert rows[0]["run_id"] != rows[1]["run_id"]
    _assert_row(rows[0], CLEAN, first)
    _assert_row(rows[1], CLEAN, second)


def test_scan_of_two_paths_appends_two_rows(history_home: Path) -> None:
    reports = scan([CLEAN, MEMORY])

    rows = _rows(history_home)
    assert len(rows) == 2
    _assert_row(rows[0], CLEAN, reports[0])
    _assert_row(rows[1], MEMORY, reports[1])
    assert rows[1]["decision"] == "BLOCK"
    assert rows[1]["reason"] == "high_finding"


def test_no_history_does_not_create_a_database(history_home: Path) -> None:
    scan_skill(CLEAN, history=False)
    scan([CLEAN], history=False)

    assert not (history_home / "history.sqlite3").exists()


def test_no_history_leaves_existing_rows(history_home: Path) -> None:
    scan_skill(CLEAN)
    before = _rows(history_home)

    scan_skill(CLEAN, history=False)
    scan([MEMORY], history=False)

    assert _rows(history_home) == before
    assert len(before) == 1


def test_failed_write_warns_and_keeps_the_report(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    blocker = tmp_path / "not-a-directory"
    blocker.write_text("x", encoding="utf-8")
    monkeypatch.setenv("SKILL_WARDEN_HOME", str(blocker))

    quiet = scan_skill(CLEAN, history=False)
    capsys.readouterr()
    saved = scan_skill(CLEAN)

    captured = capsys.readouterr()
    assert saved.verdict == quiet.verdict
    assert saved.findings == quiet.findings
    warning = next(
        line
        for line in captured.err.splitlines()
        if line.startswith("warning: history was not saved:")
    )
    assert "Format the current date" not in warning
    assert "YYYY-MM-DD" not in warning


def test_failure_before_the_hash_stores_null(
    monkeypatch: pytest.MonkeyPatch,
    history_home: Path,
) -> None:
    def boom(path: Path) -> str:
        raise RuntimeError(f"hash failed for {path.name}")

    monkeypatch.setattr("skill_warden.pipeline.load_skill", boom)

    report = scan_skill(CLEAN)

    rows = _rows(history_home)
    assert report == Report((), Verdict("BLOCK", "not_finished"))
    assert len(rows) == 1
    assert rows[0]["content_sha256"] is None
    assert rows[0]["decision"] == "BLOCK"
    assert rows[0]["reason"] == "not_finished"
    assert rows[0]["skill_path"] == str(CLEAN)
