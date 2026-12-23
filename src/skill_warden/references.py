"""Static instruction-to-file and script reference analysis."""

from __future__ import annotations

import posixpath
import re
from dataclasses import dataclass
from enum import StrEnum
from pathlib import PurePosixPath
from typing import Literal

from skill_warden.evidence import (
    Evidence,
    EvidenceConfidence,
    SourceLocation,
    make_evidence,
)
from skill_warden.snapshot import PackageSnapshot

ReferenceKind = Literal[
    "markdown_link",
    "script_invocation",
    "python_module",
    "path_reference",
    "dynamic_reference",
]


class ReferenceStatus(StrEnum):
    RESOLVED = "resolved"
    UNRESOLVED = "unresolved"
    EXAMPLE = "example"
    DYNAMIC = "dynamic"


@dataclass(frozen=True)
class FileReference:
    """A static reference from an instruction or script to another package file."""

    source_file: str
    target_path: str
    kind: ReferenceKind
    status: ReferenceStatus
    location: SourceLocation
    evidence: Evidence

    def identity(self) -> tuple[str, str, str]:
        return (self.source_file, self.target_path, self.status.value)


_MD_LINK_RE = re.compile(r"\[[^\]]+\]\(([^)\s]+)\)")
_SCRIPT_INVOKE_RE = re.compile(
    r"\b(?:python3?|bash|sh|node|ruby)\s+(?:\./)?([A-Za-z0-9_./-]+\.(?:py|sh|js|ts|mjs|rb))\b"
)
_DOTSLASH_INVOKE_RE = re.compile(
    r"(?:^|[\s`'\"(])\./([A-Za-z0-9_./-]+\.(?:py|sh|js|ts|mjs|rb))\b"
)
_PY_MODULE_RE = re.compile(r"\bpython3?\s+-m\s+([A-Za-z_][A-Za-z0-9_.]*)\b")
_NESTED_PATH_RE = re.compile(
    r"(?:^|[\s`'\"(])((?:scripts|references|docs|themes|templates|helpers|lib|assets)/[A-Za-z0-9_./-]+\.[A-Za-z0-9]+)\b"
)
_DYNAMIC_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\b(?:scripts|helpers|templates)/[^\s'\"`]*\$\{?[A-Za-z_][A-Za-z0-9_]*\}?"),
    re.compile(r"\bimportlib\.import_module\s*\("),
    re.compile(r"\b(?:subprocess\.(?:run|Popen|call)|os\.system)\s*\(\s*f['\"]"),
)
_EXAMPLE_PREFIXES = ("path/to/", "your/", "example/", "foo/", "<")
_EXAMPLE_NAMES = frozenset({"example.py", "example.sh", "foo.py", "bar.sh", "script.sh", "script.py"})


def extract_references(snapshot: PackageSnapshot) -> tuple[FileReference, ...]:
    """Identify literal and dynamic references between files inside a PackageSnapshot."""
    existing = frozenset(item.relpath for item in snapshot.files)
    references: list[FileReference] = []
    seen_per_line: set[tuple[str, int, str, str]] = set()

    for entry in snapshot.files:
        if entry.kind != "text" or entry.content is None:
            continue
        text = entry.content.decode("utf-8", errors="replace")
        is_markdown = PurePosixPath(entry.relpath).suffix.lower() in {".md", ".markdown"}
        source_dir = PurePosixPath(entry.relpath).parent.as_posix()
        if source_dir == ".":
            source_dir = ""

        for lineno, line in enumerate(text.splitlines(), start=1):
            stripped = line.strip()
            if not stripped:
                continue
            loc = SourceLocation(entry.relpath, lineno, lineno)

            for dyn_re in _DYNAMIC_PATTERNS:
                dyn = dyn_re.search(line)
                if dyn:
                    raw = dyn.group(0).strip()
                    _add_ref(
                        references,
                        seen_per_line,
                        entry.relpath,
                        raw,
                        "dynamic_reference",
                        ReferenceStatus.DYNAMIC,
                        loc,
                        stripped,
                    )

            if is_markdown:
                for match in _MD_LINK_RE.finditer(line):
                    raw_target = match.group(1).split("#", 1)[0].split("?", 1)[0].strip()
                    if not raw_target or "://" in raw_target or raw_target.startswith("mailto:"):
                        continue
                    normalized = _normalize_target(source_dir, raw_target)
                    if normalized is None:
                        continue
                    status = _classify_target(normalized, raw_target, existing)
                    _add_ref(
                        references,
                        seen_per_line,
                        entry.relpath,
                        normalized,
                        "markdown_link",
                        status,
                        loc,
                        stripped,
                    )

            for pattern in (_SCRIPT_INVOKE_RE, _DOTSLASH_INVOKE_RE):
                for match in pattern.finditer(line):
                    raw_target = match.group(1)
                    normalized = _normalize_target("", raw_target)
                    if normalized is None:
                        continue
                    status = _classify_target(normalized, raw_target, existing)
                    _add_ref(
                        references,
                        seen_per_line,
                        entry.relpath,
                        normalized,
                        "script_invocation",
                        status,
                        loc,
                        stripped,
                    )

            for match in _PY_MODULE_RE.finditer(line):
                mod = match.group(1)
                mod_path = mod.replace(".", "/")
                candidates = (f"{mod_path}.py", f"{mod_path}/__init__.py")
                resolved = next((cand for cand in candidates if cand in existing), None)
                if resolved is not None:
                    _add_ref(
                        references,
                        seen_per_line,
                        entry.relpath,
                        resolved,
                        "python_module",
                        ReferenceStatus.RESOLVED,
                        loc,
                        stripped,
                    )

            for match in _NESTED_PATH_RE.finditer(line):
                raw_target = match.group(1)
                normalized = _normalize_target("", raw_target)
                if normalized is None:
                    continue
                status = _classify_target(normalized, raw_target, existing)
                _add_ref(
                    references,
                    seen_per_line,
                    entry.relpath,
                    normalized,
                    "path_reference",
                    status,
                    loc,
                    stripped,
                )

    return tuple(references)


def _normalize_target(source_dir: str, raw: str) -> str | None:
    if not raw or raw.startswith("/"):
        return None
    joined = posixpath.join(source_dir, raw) if source_dir else raw
    norm = posixpath.normpath(joined)
    if norm in {"", "."} or norm.startswith("../"):
        return None
    return norm


def _classify_target(normalized: str, raw: str, existing: frozenset[str]) -> ReferenceStatus:
    if normalized in existing:
        return ReferenceStatus.RESOLVED
    lowered = raw.lower()
    basename = PurePosixPath(normalized).name.lower()
    if (
        lowered.startswith(_EXAMPLE_PREFIXES)
        or basename in _EXAMPLE_NAMES
        or "<" in raw
        or ">" in raw
    ):
        return ReferenceStatus.EXAMPLE
    return ReferenceStatus.UNRESOLVED


def _add_ref(
    references: list[FileReference],
    seen: set[tuple[str, int, str, str]],
    source_file: str,
    target_path: str,
    kind: ReferenceKind,
    status: ReferenceStatus,
    location: SourceLocation,
    snippet: str,
) -> None:
    key = (source_file, location.start_line or 0, target_path, status.value)
    if key in seen:
        return
    seen.add(key)
    ev = make_evidence(
        detector_id=f"references.{kind}",
        location=location,
        category="file_reference",
        snippet=snippet,
        attributes={"target": target_path, "kind": kind, "status": status.value},
        confidence=EvidenceConfidence.HIGH
        if status is ReferenceStatus.RESOLVED
        else EvidenceConfidence.MEDIUM,
        provenance="static:references",
    )
    references.append(
        FileReference(
            source_file=source_file,
            target_path=target_path,
            kind=kind,
            status=status,
            location=location,
            evidence=ev,
        )
    )
