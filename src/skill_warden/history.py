"""Tamper-evident scan history. The M1 table is dropped, not migrated."""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime
from importlib.resources import files
from pathlib import Path

from skill_warden import __version__
from skill_warden.errors import RedactionError
from skill_warden.models import Finding, Report, Severity, Source
from skill_warden.paths import data_dir
from skill_warden.redact import contains_secret
from skill_warden.static.rules import rules_sha256


@dataclass(frozen=True)
class StoredRun:
    run_id: str
    skill_path: str
    skill_name: str
    content_sha256: str | None
    decision: str
    reason: str
    detail: str
    findings: tuple[Finding, ...]
    decided_at: str


def record(
    path: Path,
    report: Report,
    content_sha256: str | None,
    secrets: list[str] | None = None,
) -> str:
    """Append one run. A secret in an excerpt rolls the transaction back."""
    for finding in report.findings:
        if contains_secret(finding.excerpt, list(secrets or [])):
            raise RedactionError("redaction")
    directory = data_dir()
    directory.mkdir(parents=True, exist_ok=True)
    database = directory / "history.sqlite3"
    now = datetime.now(UTC).isoformat()
    run_id = str(report.outcome.run_id) if report.outcome is not None else _new_id()
    status = report.outcome.status if report.outcome is not None else "error"
    stages = sorted(report.outcome.stages_requested) if report.outcome is not None else []
    coverage = {item.stage: item.status for item in report.coverage}
    name = report.skill.name if report.skill is not None else Path(path).name
    version = report.outcome.hash_version if report.outcome is not None else 2
    approval_id = None
    if report.verdict.approval is not None and report.verdict.reason == "approved":
        approval_id = report.verdict.approval.id
    digest = _findings_digest(report.findings)
    rules = rules_sha256()
    conn = sqlite3.connect(database)
    try:
        conn.isolation_level = None
        _prepare(conn)
        conn.execute("BEGIN IMMEDIATE")
        try:
            previous = conn.execute(
                "SELECT payload_hash FROM verdicts ORDER BY rowid DESC LIMIT 1"
            ).fetchone()
            prev = "" if previous is None else str(previous[0])
            payload = _payload_hash(
                run_id=run_id,
                content_sha256=content_sha256,
                hash_version=version,
                decision=report.verdict.decision,
                reason=report.verdict.reason,
                detail=report.verdict.detail,
                approval_id=approval_id,
                findings_digest=digest,
                tool_version=__version__,
                rules_sha256=rules,
                decided_at=now,
                prev_hash=prev,
            )
            conn.execute(
                """
                INSERT INTO runs (
                  run_id, skill_path, skill_name, content_sha256, hash_version,
                  started_at, finished_at, status, stages, coverage, tool_version,
                  semgrep_version, rules_sha256, reader_label, reader_answered_by, agent_label
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    run_id,
                    os.fspath(Path(path)),
                    name,
                    content_sha256,
                    version,
                    now,
                    now,
                    status,
                    json.dumps(stages),
                    json.dumps(coverage, sort_keys=True),
                    __version__,
                    None,
                    rules,
                    None,
                    None,
                    None,
                ),
            )
            conn.executemany(
                """
                INSERT INTO findings (
                  run_id, source, rule_id, severity, file, line, excerpt, evidence_hash
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        run_id,
                        finding.source.value,
                        finding.rule_id,
                        finding.severity.value,
                        finding.file,
                        finding.line,
                        finding.excerpt,
                        finding.evidence_hash,
                    )
                    for finding in report.findings
                ],
            )
            conn.execute(
                """
                INSERT INTO verdicts (
                  run_id, decision, reason, detail, approval_id, payload_hash, prev_hash, decided_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    run_id,
                    report.verdict.decision,
                    report.verdict.reason,
                    report.verdict.detail,
                    approval_id,
                    payload,
                    prev,
                    now,
                ),
            )
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise
    finally:
        conn.close()
    return run_id


def list_runs(limit: int = 20) -> list[StoredRun]:
    database = data_dir() / "history.sqlite3"
    if not database.exists():
        return []
    with sqlite3.connect(database) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            """
            SELECT runs.run_id, skill_path, skill_name, content_sha256,
                   decision, reason, detail, decided_at
            FROM runs JOIN verdicts ON runs.run_id = verdicts.run_id
            ORDER BY verdicts.rowid DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
    return [
        StoredRun(
            str(row["run_id"]),
            str(row["skill_path"]),
            str(row["skill_name"]),
            row["content_sha256"],
            str(row["decision"]),
            str(row["reason"]),
            str(row["detail"]),
            (),
            str(row["decided_at"]),
        )
        for row in rows
    ]


def get_run(run_id: str) -> StoredRun | None:
    database = data_dir() / "history.sqlite3"
    if not database.exists():
        return None
    with sqlite3.connect(database) as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            """
            SELECT runs.run_id, skill_path, skill_name, content_sha256,
                   decision, reason, detail, decided_at
            FROM runs JOIN verdicts ON runs.run_id = verdicts.run_id
            WHERE runs.run_id = ?
            """,
            (run_id,),
        ).fetchone()
        if row is None:
            return None
        found = conn.execute(
            """
            SELECT source, rule_id, severity, file, line, excerpt, evidence_hash
            FROM findings WHERE run_id = ?
            """,
            (run_id,),
        ).fetchall()
    findings = tuple(_finding(item) for item in found)
    return StoredRun(
        str(row["run_id"]),
        str(row["skill_path"]),
        str(row["skill_name"]),
        row["content_sha256"],
        str(row["decision"]),
        str(row["reason"]),
        str(row["detail"]),
        findings,
        str(row["decided_at"]),
    )


def verify() -> list[str]:
    """Recompute the verdict chain. Each problem names the run id."""
    database = data_dir() / "history.sqlite3"
    if not database.exists():
        return []
    problems: list[str] = []
    with sqlite3.connect(database) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            """
            SELECT runs.run_id, runs.content_sha256, runs.hash_version, runs.tool_version,
                   runs.rules_sha256, verdicts.decision, verdicts.reason, verdicts.detail,
                   verdicts.approval_id, verdicts.payload_hash, verdicts.prev_hash, verdicts.decided_at
            FROM verdicts JOIN runs ON runs.run_id = verdicts.run_id
            ORDER BY verdicts.rowid
            """
        ).fetchall()
        previous = ""
        for row in rows:
            findings = conn.execute(
                """
                SELECT source, rule_id, severity, file, line, excerpt, evidence_hash
                FROM findings WHERE run_id = ?
                """,
                (row["run_id"],),
            ).fetchall()
            digest = _findings_digest(tuple(_finding(item) for item in findings))
            expected = _payload_hash(
                run_id=str(row["run_id"]),
                content_sha256=row["content_sha256"],
                hash_version=int(row["hash_version"]),
                decision=str(row["decision"]),
                reason=str(row["reason"]),
                detail=str(row["detail"]),
                approval_id=row["approval_id"],
                findings_digest=digest,
                tool_version=str(row["tool_version"]),
                rules_sha256=str(row["rules_sha256"]),
                decided_at=str(row["decided_at"]),
                prev_hash=previous,
            )
            if row["prev_hash"] != previous or row["payload_hash"] != expected:
                problems.append(str(row["run_id"]))
            previous = str(row["payload_hash"])
    return problems


def _prepare(conn: sqlite3.Connection) -> None:
    columns = [item[1] for item in conn.execute("PRAGMA table_info(runs)").fetchall()]
    if "report_json" in columns:
        conn.execute("DROP TABLE IF EXISTS verdicts")
        conn.execute("DROP TABLE IF EXISTS findings")
        conn.execute("DROP TABLE runs")
    schema = files("skill_warden").joinpath("schema", "history.sql").read_text(encoding="utf-8")
    conn.executescript(schema)


def _payload_hash(**fields: object) -> str:
    raw = json.dumps(fields, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode()).hexdigest()


def _findings_digest(findings: tuple[Finding, ...]) -> str:
    rows = sorted(
        (
            (
                finding.source.value,
                finding.rule_id,
                finding.severity.value,
                finding.file,
                finding.line,
                finding.evidence_hash,
            )
            for finding in findings
        ),
        key=lambda item: (*item[:4], -1 if item[4] is None else item[4], item[5]),
    )
    raw = json.dumps(rows, separators=(",", ":"))
    return hashlib.sha256(raw.encode()).hexdigest()


def _finding(item: sqlite3.Row) -> Finding:
    return Finding(
        Source(str(item["source"])),
        str(item["rule_id"]),
        Severity(str(item["severity"])),
        str(item["file"]),
        item["line"],
        str(item["excerpt"]),
        str(item["evidence_hash"]),
    )


def _new_id() -> str:
    from uuid import uuid4

    return str(uuid4())
