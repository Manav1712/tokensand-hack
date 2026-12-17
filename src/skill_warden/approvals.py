"""Content-hash approvals. The file is never read from the skill or the cwd."""

from __future__ import annotations

import os
import tomllib
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

from skill_warden.models import Approval
from skill_warden.paths import config_dir

_KEYS = {
    "id",
    "content_sha256",
    "hash_version",
    "accepted",
    "reason",
    "approved_at",
    "run_id",
    "tool_version",
}


class ApprovalsError(Exception):
    def __init__(self, message: str) -> None:
        self.message = message
        super().__init__(message)


class ApprovalStore:
    def __init__(self, path: Path) -> None:
        self.path = path

    @classmethod
    def user(cls) -> ApprovalStore:
        return cls(config_dir() / "approvals.toml")

    def for_hash(self, content_sha256: str) -> Approval | None:
        matches = [
            item
            for item in self.load()
            if item.content_sha256 == content_sha256 and item.hash_version == 2
        ]
        if not matches:
            return None
        return matches[-1]

    def load(self) -> list[Approval]:
        approvals, _versions = self._entries()
        return approvals

    def add(self, approval: Approval, tool_version: str) -> None:
        current, versions = self._entries()
        current.append(approval)
        versions[approval.id] = tool_version
        self._write(current, versions)

    def revoke(self, approval_id: str) -> bool:
        current, versions = self._entries()
        kept = [item for item in current if item.id != approval_id]
        if len(kept) == len(current):
            return False
        versions.pop(approval_id, None)
        self._write(kept, versions)
        return True

    def _entries(self) -> tuple[list[Approval], dict[str, str]]:
        if not self.path.exists():
            return [], {}
        text = self.path.read_text(encoding="utf-8")
        try:
            data = tomllib.loads(text)
        except tomllib.TOMLDecodeError as exc:
            raise ApprovalsError(f"{self.path.name}:{getattr(exc, 'lineno', 1)}") from None
        if not isinstance(data, dict):
            raise ApprovalsError(f"{self.path.name}:1")
        unknown = set(data) - {"approval"}
        if unknown:
            key = min(unknown)
            raise ApprovalsError(f"{self.path.name}:{_line(text, key)}: {key}")
        rows = data.get("approval", [])
        if not isinstance(rows, list):
            raise ApprovalsError(f"{self.path.name}:{_line(text, 'approval')}")
        approvals = [_approval(text, row) for row in rows]
        versions = {
            str(row["id"]): str(row.get("tool_version") or "")
            for row in rows
            if isinstance(row, dict)
        }
        return approvals, versions

    def _write(self, approvals: list[Approval], versions: dict[str, str]) -> None:
        lines = []
        for item in approvals:
            version = versions.get(item.id, "")
            lines.append("[[approval]]")
            lines.append(f"id = {_quote(item.id)}")
            lines.append(f"content_sha256 = {_quote(item.content_sha256)}")
            lines.append(f"hash_version = {item.hash_version}")
            accepted = ", ".join(_quote(rule) for rule in sorted(item.accepted))
            lines.append(f"accepted = [{accepted}]")
            lines.append(f"reason = {_quote(item.reason)}")
            lines.append(f"approved_at = {_quote(item.approved_at)}")
            lines.append(f"run_id = {_quote(str(item.run_id))}")
            lines.append(f"tool_version = {_quote(version)}")
            lines.append("")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(".toml.tmp")
        temporary.write_text("\n".join(lines), encoding="utf-8")
        os.replace(temporary, self.path)


def _approval(text: str, row: object) -> Approval:
    if not isinstance(row, dict):
        raise ApprovalsError("approvals.toml:1")
    unknown = set(row) - _KEYS
    if unknown:
        key = min(unknown)
        raise ApprovalsError(f"approvals.toml:{_line(text, key)}: {key}")
    missing = _KEYS - set(row)
    if missing:
        key = min(missing)
        raise ApprovalsError(f"approvals.toml:{_line(text, 'approval')}: {key}")
    version = row["hash_version"]
    if isinstance(version, bool) or not isinstance(version, int) or version != 2:
        raise ApprovalsError(f"approvals.toml:{_line(text, 'hash_version')}: hash_version")
    accepted = row["accepted"]
    if not isinstance(accepted, list) or any(not isinstance(item, str) for item in accepted):
        raise ApprovalsError(f"approvals.toml:{_line(text, 'accepted')}: accepted")
    try:
        run_id = UUID(str(row["run_id"]))
    except ValueError:
        raise ApprovalsError(f"approvals.toml:{_line(text, 'run_id')}: run_id") from None
    for key in ("id", "content_sha256", "reason", "approved_at"):
        if not isinstance(row[key], str) or not row[key]:
            raise ApprovalsError(f"approvals.toml:{_line(text, key)}: {key}")
    return Approval(
        str(row["id"]),
        str(row["content_sha256"]),
        2,
        frozenset(str(item) for item in accepted),
        str(row["reason"]),
        str(row["approved_at"]),
        run_id,
    )


def _line(text: str, key: str) -> int:
    for number, line in enumerate(text.splitlines(), start=1):
        if line.strip().startswith(key):
            return number
    return 1


def _quote(value: str) -> str:
    return json_escape(value)


def json_escape(value: str) -> str:
    import json

    return json.dumps(value)


def new_approval(
    content_sha256: str,
    accepted: frozenset[str],
    reason: str,
    run_id: UUID,
) -> Approval:
    return Approval(
        uuid4().hex,
        content_sha256,
        2,
        accepted,
        reason,
        datetime.now(UTC).date().isoformat(),
        run_id,
    )
