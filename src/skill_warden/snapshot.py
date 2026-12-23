"""Immutable package snapshots that hash and analyze the exact same captured bytes."""

from __future__ import annotations

import hashlib
import os
import stat
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Literal

from skill_warden.frontmatter import read_frontmatter
from skill_warden.intake import (
    MAX_FILE_BYTES,
    MAX_FILES,
    MAX_TOTAL_BYTES,
    case_collisions,
    nfkc_collisions,
)
from skill_warden.models import FileEntry, Finding, Severity, SkillRecord, Source

_EXECUTE = stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH
_TEXT_EXTENSIONS = frozenset(
    {".md", ".txt", ".sh", ".py", ".js", ".ts", ".json", ".yaml", ".yml", ".toml"}
)
_MACHO = (
    b"\xfe\xed\xfa\xce",
    b"\xfe\xed\xfa\xcf",
    b"\xce\xfa\xed\xfe",
    b"\xcf\xfa\xed\xfe",
    b"\xca\xfe\xba\xbe",
)


@dataclass(frozen=True)
class SnapshotFile:
    """One captured regular file inside a skill package."""

    relpath: str
    size: int
    kind: Literal["text", "binary"]
    executable: bool
    sha256: str
    content: bytes | None = None

    def to_file_entry(self) -> FileEntry:
        return FileEntry(self.relpath, self.size, self.kind, self.executable)


@dataclass(frozen=True)
class PackageSnapshot:
    """Immutable snapshot of a complete skill package."""

    skill_id: str
    root: str
    revision: str | None
    content_sha256: str | None
    hash_version: int = 2
    files: tuple[SnapshotFile, ...] = ()
    intake_findings: tuple[Finding, ...] = ()
    limitations: tuple[str, ...] = ()

    def file_map(self) -> dict[str, SnapshotFile]:
        return {item.relpath: item for item in self.files}

    def text_of(self, relpath: str) -> str | None:
        item = self.file_map().get(relpath)
        if item is None or item.kind != "text" or item.content is None:
            return None
        try:
            return item.content.decode("utf-8")
        except UnicodeDecodeError:
            return None

    def to_skill_record(self, path: Path) -> SkillRecord:
        return SkillRecord(
            path=path,
            name=self.skill_id,
            content_sha256=self.content_sha256,
            hash_version=self.hash_version,
            files=tuple(item.to_file_entry() for item in self.files),
        )


def hash_snapshot_files(files: Sequence[SnapshotFile]) -> str | None:
    """Compute content hash v2 directly from captured snapshot bytes."""
    digest = hashlib.sha256()
    for item in sorted(files, key=lambda entry: entry.relpath):
        if item.content is None:
            return None
        rel_b = os.fsencode(item.relpath)
        digest.update(len(rel_b).to_bytes(8, "big"))
        digest.update(rel_b)
        digest.update(b"x" if item.executable else b"-")
        digest.update(len(item.content).to_bytes(8, "big"))
        digest.update(item.content)
    return digest.hexdigest()


def snapshot_from_entries(
    entries: Sequence[tuple[str, bytes, bool]],
    *,
    skill_id: str,
    root: str,
    revision: str | None = None,
    intake_findings: Sequence[Finding] = (),
    limitations: Sequence[str] = (),
    max_files: int = MAX_FILES,
    max_total_bytes: int = MAX_TOTAL_BYTES,
    max_file_bytes: int = MAX_FILE_BYTES,
) -> PackageSnapshot:
    """Construct an immutable PackageSnapshot from raw ``(relpath, content, executable)`` tuples."""
    findings = list(intake_findings)
    notes = list(limitations)
    ordered = sorted(entries, key=lambda item: item[0])
    relpaths = [rel for rel, _data, _exe in ordered]

    if len(ordered) > max_files:
        findings.append(
            _finding("too_large", Severity.ERROR, excerpt=f"file count cap is {max_files}")
        )
        notes.append(f"file count exceeds cap ({max_files})")
    total = sum(len(data) for _rel, data, _exe in ordered)
    if total > max_total_bytes:
        findings.append(
            _finding(
                "too_large",
                Severity.ERROR,
                excerpt=f"total size cap is {max_total_bytes} bytes",
            )
        )
        notes.append(f"total size exceeds cap ({max_total_bytes} bytes)")

    oversized = [rel for rel, data, _exe in ordered if len(data) > max_file_bytes]
    if oversized:
        findings.append(
            _finding(
                "too_large",
                Severity.ERROR,
                file=oversized[0],
                excerpt=f"file size cap is {max_file_bytes} bytes",
            )
        )
        notes.append(f"file exceeds size cap: {oversized[0]}")

    captured: list[SnapshotFile] = []
    for rel, data, executable in ordered:
        size = len(data)
        file_sha = hashlib.sha256(data).hexdigest()
        if size > max_file_bytes:
            captured.append(SnapshotFile(rel, size, "binary", executable, file_sha, None))
            continue
        kind, extra = _classify_bytes(rel, data, executable)
        findings.extend(extra)
        captured.append(SnapshotFile(rel, size, kind, executable, file_sha, data))

    findings.extend(case_collisions(relpaths))
    findings.extend(nfkc_collisions(relpaths))

    resolved_id = _resolve_skill_id(skill_id, captured, findings)
    has_error = any(item.severity is Severity.ERROR for item in findings)
    content_sha256 = None if has_error else hash_snapshot_files(captured)
    return PackageSnapshot(
        skill_id=resolved_id,
        root=root,
        revision=revision,
        content_sha256=content_sha256,
        hash_version=2,
        files=tuple(captured),
        intake_findings=tuple(findings),
        limitations=tuple(dict.fromkeys(notes)),
    )


def snapshot_from_directory(
    path: Path,
    *,
    revision: str | None = None,
    skill_id: str | None = None,
    root_label: str | None = None,
    max_files: int = MAX_FILES,
    max_total_bytes: int = MAX_TOTAL_BYTES,
    max_file_bytes: int = MAX_FILE_BYTES,
) -> PackageSnapshot:
    """Capture an immutable PackageSnapshot from a local directory without following internal links."""
    raw = Path(path)
    label = str(raw) if root_label is None else root_label
    default_id = raw.name if skill_id is None else skill_id
    if raw.is_symlink():
        try:
            root = raw.resolve()
        except OSError:
            return PackageSnapshot(
                skill_id=default_id,
                root=label,
                revision=revision,
                content_sha256=None,
                intake_findings=(_finding("unreadable", Severity.ERROR),),
                limitations=("symlink root could not be resolved",),
            )
    else:
        root = raw
    if not root.is_dir():
        return PackageSnapshot(
            skill_id=default_id,
            root=label,
            revision=revision,
            content_sha256=None,
            intake_findings=(_finding("unreadable", Severity.ERROR),),
            limitations=("package root is not a directory",),
        )

    findings: list[Finding] = []
    limitations: list[str] = []
    raw_entries: list[tuple[str, bytes, bool]] = []
    relpaths: list[str] = []

    def onerror(error: OSError) -> None:
        rel = _relative(root, error.filename)
        if not _is_utf8(rel):
            findings.append(_finding("bad_filename", Severity.ERROR, excerpt="invalid utf-8 name"))
            limitations.append("invalid utf-8 filename")
            return
        findings.append(_finding("unreadable", Severity.ERROR, file=rel))
        limitations.append(f"unreadable path: {rel or '.'}")

    for dirpath, dirnames, filenames in os.walk(root, onerror=onerror):
        directory = Path(dirpath)
        kept: list[str] = []
        for name in sorted(dirnames):
            child = directory / name
            rel = _relative(root, child)
            if not _is_utf8(rel):
                findings.append(
                    _finding("bad_filename", Severity.ERROR, excerpt="invalid utf-8 name")
                )
                limitations.append("invalid utf-8 filename")
                continue
            if child.is_symlink():
                findings.append(_finding("symlink", Severity.ERROR, file=rel))
                limitations.append(f"internal symlink rejected: {rel}")
                relpaths.append(rel)
                continue
            kept.append(name)
        dirnames[:] = kept

        for name in sorted(filenames):
            child = directory / name
            rel = _relative(root, child)
            if not _is_utf8(rel):
                findings.append(
                    _finding("bad_filename", Severity.ERROR, excerpt="invalid utf-8 name")
                )
                limitations.append("invalid utf-8 filename")
                continue
            relpaths.append(rel)
            if child.is_symlink():
                findings.append(_finding("symlink", Severity.ERROR, file=rel))
                limitations.append(f"internal symlink rejected: {rel}")
                continue
            try:
                info = child.lstat()
            except OSError:
                findings.append(_finding("unreadable", Severity.ERROR, file=rel))
                limitations.append(f"unreadable file: {rel}")
                continue
            if not stat.S_ISREG(info.st_mode):
                findings.append(_finding("unreadable", Severity.ERROR, file=rel))
                limitations.append(f"non-regular file rejected: {rel}")
                continue
            executable = bool(info.st_mode & _EXECUTE)
            if info.st_size > max_file_bytes:
                findings.append(
                    _finding(
                        "too_large",
                        Severity.ERROR,
                        file=rel,
                        excerpt=f"file size cap is {max_file_bytes} bytes",
                    )
                )
                limitations.append(f"file exceeds size cap: {rel}")
                continue
            try:
                data = child.read_bytes()
            except OSError:
                findings.append(_finding("unreadable", Severity.ERROR, file=rel))
                limitations.append(f"unreadable file: {rel}")
                continue
            raw_entries.append((rel, data, executable))

    return snapshot_from_entries(
        raw_entries,
        skill_id=default_id,
        root=label,
        revision=revision,
        intake_findings=findings,
        limitations=limitations,
        max_files=max_files,
        max_total_bytes=max_total_bytes,
        max_file_bytes=max_file_bytes,
    )


def _classify_bytes(
    relpath: str,
    data: bytes,
    executable: bool,
) -> tuple[Literal["text", "binary"], tuple[Finding, ...]]:
    try:
        data.decode("utf-8")
        return "text", ()
    except UnicodeDecodeError:
        findings: list[Finding] = []
        if PurePosixPath(relpath).suffix.lower() in _TEXT_EXTENSIONS:
            findings.append(_finding("undecodable_text", Severity.MEDIUM, file=relpath))
        if executable or relpath.startswith("scripts/") or _magic(data):
            findings.append(_finding("opaque_binary", Severity.MEDIUM, file=relpath))
        elif not findings:
            findings.append(_finding("binary_file", Severity.INFO, file=relpath))
        return "binary", tuple(findings)


def _magic(data: bytes) -> bool:
    if data.startswith((b"\x7fELF", b"MZ", b"\x00asm")):
        return True
    return data.startswith(_MACHO)


def _resolve_skill_id(
    default_id: str,
    files: Sequence[SnapshotFile],
    findings: list[Finding],
) -> str:
    skill_md = next(
        (item for item in files if item.relpath == "SKILL.md" and item.kind == "text"),
        None,
    )
    if skill_md is None or skill_md.content is None:
        findings.append(_finding("frontmatter_invalid", Severity.INFO, file="SKILL.md"))
        return default_id
    result = read_frontmatter(skill_md.content.decode("utf-8"))
    findings.extend(result.findings)
    return result.name if result.name is not None else default_id


def _is_utf8(relpath: str) -> bool:
    try:
        relpath.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def _relative(root: Path, raw: object) -> str:
    if isinstance(raw, bytes):
        candidate = Path(os.fsdecode(raw))
    elif isinstance(raw, Path):
        candidate = raw
    elif isinstance(raw, str):
        candidate = Path(raw)
    else:
        return ""
    try:
        relative = candidate.relative_to(root)
    except ValueError:
        return ""
    text = relative.as_posix()
    return "" if text == "." else text


def _finding(
    rule_id: str,
    severity: Severity,
    *,
    file: str = "",
    excerpt: str = "",
) -> Finding:
    return Finding(Source.INTAKE, rule_id, severity, file=file, excerpt=excerpt)
