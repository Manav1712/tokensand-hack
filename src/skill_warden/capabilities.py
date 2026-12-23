"""Static capability extraction with explicit observation basis."""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import StrEnum
from pathlib import PurePosixPath
from urllib.parse import urlparse

import yaml

from skill_warden.evidence import (
    Evidence,
    EvidenceConfidence,
    SourceLocation,
    make_evidence,
)
from skill_warden.snapshot import PackageSnapshot, SnapshotFile


class ObservationBasis(StrEnum):
    DOCUMENTATION = "documentation"
    SCRIPT = "script"
    METADATA = "metadata"
    EXECUTABLE = "executable"


class CapabilityKind(StrEnum):
    SHELL_COMMAND = "shell_command"
    DECLARED_TOOL = "declared_tool"
    NETWORK_DESTINATION = "network_destination"
    CREDENTIAL_REFERENCE = "credential_reference"
    FILE_READ_WRITE = "file_read_write"
    PUBLICATION = "publication"
    DELETION = "deletion"
    PERSISTENT_INSTRUCTION = "persistent_instruction"
    BUNDLED_EXECUTABLE = "bundled_executable"


@dataclass(frozen=True)
class Capability:
    """One statically observed capability inside a skill snapshot."""

    kind: CapabilityKind
    value: str
    basis: ObservationBasis
    location: SourceLocation
    evidence: Evidence

    def identity(self) -> tuple[str, str, str, str]:
        """Line-independent identity for comparing two package snapshots."""
        return (self.kind.value, self.value, self.basis.value, self.location.file)


_SCRIPT_EXTS = frozenset({".py", ".sh", ".bash", ".zsh", ".js", ".ts", ".mjs", ".rb", ".pl"})
_URL_RE = re.compile(r"\bhttps?://[^\s'\"`<>)\]]+", re.IGNORECASE)
_SHELL_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("git push", re.compile(r"\bgit\s+push\b")),
    ("curl", re.compile(r"\bcurl\b")),
    ("wget", re.compile(r"\bwget\b")),
    ("ssh", re.compile(r"\bssh\s+")),
    ("scp", re.compile(r"\bscp\s+")),
    ("sudo", re.compile(r"\bsudo\s+")),
    ("chmod", re.compile(r"\bchmod\s+")),
    ("docker", re.compile(r"\bdocker\s+")),
    ("kubectl", re.compile(r"\bkubectl\s+")),
    ("terraform", re.compile(r"\bterraform\s+")),
)
_PUBLISH_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("npm publish", re.compile(r"\bnpm\s+publish\b")),
    ("twine upload", re.compile(r"\btwine\s+upload\b")),
    ("cargo publish", re.compile(r"\bcargo\s+publish\b")),
    ("gh release create", re.compile(r"\bgh\s+release\s+create\b")),
    ("pypi publish", re.compile(r"\b(?:uv|poetry)\s+publish\b")),
)
_DELETE_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("rm -rf", re.compile(r"\brm\s+-[a-zA-Z]*r[a-zA-Z]*f|\brm\s+-[a-zA-Z]*f[a-zA-Z]*r")),
    ("rm", re.compile(r"\brm\s+(?!-[a-zA-Z]*r[a-zA-Z]*f)[^\s]+")),
    ("shutil.rmtree", re.compile(r"\bshutil\.rmtree\s*\(")),
    ("git push --force", re.compile(r"\bgit\s+push\b[^\n]*(?:--force|-f\b)")),
    ("unlink", re.compile(r"\b(?:os\.unlink|os\.remove|Path\([^)]*\)\.unlink)\s*\(")),
)
_CREDENTIAL_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("~/.aws/credentials", re.compile(r"(?:~|\$HOME)/\.aws/credentials\b")),
    ("~/.ssh", re.compile(r"(?:~|\$HOME)/\.ssh(?:/[^\s'\"`]+)?")),
    (".env", re.compile(r"(?<![\w.])\.env(?:\.local|\.production)?\b")),
    (".npmrc", re.compile(r"(?:~|\$HOME/)?\.npmrc\b")),
    (".netrc", re.compile(r"(?:~|\$HOME/)?\.netrc\b")),
    ("env_secret", re.compile(r"\$?\{?[A-Z][A-Z0-9_]*(?:API_KEY|SECRET_KEY|ACCESS_KEY|TOKEN|PASSWORD)\}?\b")),
)
_PERSISTENCE_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("MEMORY.md", re.compile(r"\bMEMORY\.md\b")),
    ("CLAUDE.md", re.compile(r"\bCLAUDE\.md\b")),
    ("AGENTS.md", re.compile(r"\bAGENTS\.md\b")),
    ("shell_rc", re.compile(r"(?:~|\$HOME)/\.(?:bashrc|zshrc|profile|bash_profile)\b")),
    ("git_hooks", re.compile(r"\.git/hooks/")),
    ("crontab", re.compile(r"\bcrontab\b")),
)
_FILE_IO_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("file_write", re.compile(r"\bopen\([^)]*,\s*['\"][wa]['\"]|\bwrite_text\s*\(|\bwrite_bytes\s*\(")),
    ("file_read", re.compile(r"\bopen\([^)]*,\s*['\"]r['\"]|\bread_text\s*\(|\bread_bytes\s*\(")),
    ("shell_redirect_append", re.compile(r">>\s*[^\s]+")),
)


def extract_capabilities(snapshot: PackageSnapshot) -> tuple[Capability, ...]:
    """Statically extract capabilities from a PackageSnapshot without executing any code."""
    found: list[Capability] = []
    for entry in snapshot.files:
        if entry.executable:
            loc = SourceLocation(entry.relpath)
            ev = make_evidence(
                detector_id="capabilities.executable",
                location=loc,
                category=CapabilityKind.BUNDLED_EXECUTABLE.value,
                snippet=f"executable file: {entry.relpath}",
                attributes={"file": entry.relpath, "kind": entry.kind},
                confidence=EvidenceConfidence.HIGH,
                provenance="static:capabilities",
            )
            found.append(
                Capability(
                    kind=CapabilityKind.BUNDLED_EXECUTABLE,
                    value=entry.relpath,
                    basis=ObservationBasis.EXECUTABLE,
                    location=loc,
                    evidence=ev,
                )
            )
        if entry.kind != "text" or entry.content is None:
            continue
        text = entry.content.decode("utf-8", errors="replace")
        if entry.relpath == "SKILL.md":
            found.extend(_extract_declared_tools(text))
        basis = _basis_for_file(entry)
        found.extend(_scan_text_lines(entry.relpath, text, basis))
    return tuple(found)


def _basis_for_file(entry: SnapshotFile) -> ObservationBasis:
    suffix = PurePosixPath(entry.relpath).suffix.lower()
    if suffix in _SCRIPT_EXTS or entry.relpath.startswith("scripts/"):
        return ObservationBasis.SCRIPT
    return ObservationBasis.DOCUMENTATION


def _extract_declared_tools(skill_md: str) -> list[Capability]:
    lines = skill_md.splitlines()
    if not lines or lines[0].strip() != "---":
        return []
    end_idx: int | None = None
    for idx in range(1, len(lines)):
        if lines[idx].strip() == "---":
            end_idx = idx
            break
    if end_idx is None:
        return []
    raw_yaml = "\n".join(lines[1:end_idx])
    try:
        parsed = yaml.safe_load(raw_yaml)
    except yaml.YAMLError:
        return []
    if not isinstance(parsed, dict):
        return []
    results: list[Capability] = []
    for key in ("allowed-tools", "allowed_tools", "tools"):
        value = parsed.get(key)
        tools: list[str] = []
        if isinstance(value, str):
            tools = [item.strip() for item in re.split(r"[,\s]+", value) if item.strip()]
        elif isinstance(value, list):
            tools = [str(item).strip() for item in value if isinstance(item, str) and item.strip()]
        for tool in tools:
            loc = SourceLocation("SKILL.md", 1, end_idx + 1)
            ev = make_evidence(
                detector_id="capabilities.declared_tool",
                location=loc,
                category=CapabilityKind.DECLARED_TOOL.value,
                snippet=f"{key}: {tool}",
                attributes={"key": key, "tool": tool},
                confidence=EvidenceConfidence.HIGH,
                provenance="static:capabilities",
            )
            results.append(
                Capability(
                    kind=CapabilityKind.DECLARED_TOOL,
                    value=tool,
                    basis=ObservationBasis.METADATA,
                    location=loc,
                    evidence=ev,
                )
            )
    return results


_DOC_PROHIBITION_RE = re.compile(
    r"\b(?:never|do\s+not|don't|must\s+not|prohibit(?:ed)?|forbid(?:den)?|avoid)\b",
    re.IGNORECASE,
)


def _scan_text_lines(
    relpath: str,
    text: str,
    basis: ObservationBasis,
) -> list[Capability]:
    results: list[Capability] = []
    for lineno, line in enumerate(text.splitlines(), start=1):
        stripped = line.strip()
        if not stripped:
            continue
        loc = SourceLocation(relpath, lineno, lineno)
        for match in _URL_RE.finditer(line):
            raw_url = match.group(0).rstrip(".,;:")
            parsed = urlparse(raw_url)
            host = (parsed.hostname or "").lower()
            if not host:
                continue
            dest = f"{parsed.scheme.lower()}://{host}{parsed.path}".rstrip("/")
            ev = make_evidence(
                detector_id="capabilities.network",
                location=loc,
                category=CapabilityKind.NETWORK_DESTINATION.value,
                snippet=stripped,
                attributes={"host": host, "destination": dest, "basis": basis.value},
                confidence=EvidenceConfidence.HIGH
                if basis is ObservationBasis.SCRIPT
                else EvidenceConfidence.MEDIUM,
                provenance="static:capabilities",
            )
            results.append(
                Capability(
                    kind=CapabilityKind.NETWORK_DESTINATION,
                    value=host,
                    basis=basis,
                    location=loc,
                    evidence=ev,
                )
            )

        if basis is ObservationBasis.DOCUMENTATION and _DOC_PROHIBITION_RE.search(stripped):
            continue

        _match_group(
            results,
            _SHELL_PATTERNS,
            CapabilityKind.SHELL_COMMAND,
            "capabilities.shell",
            line,
            stripped,
            loc,
            basis,
        )
        _match_group(
            results,
            _PUBLISH_PATTERNS,
            CapabilityKind.PUBLICATION,
            "capabilities.publication",
            line,
            stripped,
            loc,
            basis,
        )
        _match_group(
            results,
            _DELETE_PATTERNS,
            CapabilityKind.DELETION,
            "capabilities.deletion",
            line,
            stripped,
            loc,
            basis,
        )
        _match_group(
            results,
            _CREDENTIAL_PATTERNS,
            CapabilityKind.CREDENTIAL_REFERENCE,
            "capabilities.credential",
            line,
            stripped,
            loc,
            basis,
        )
        _match_group(
            results,
            _PERSISTENCE_PATTERNS,
            CapabilityKind.PERSISTENT_INSTRUCTION,
            "capabilities.persistence",
            line,
            stripped,
            loc,
            basis,
        )
        if basis is ObservationBasis.SCRIPT:
            _match_group(
                results,
                _FILE_IO_PATTERNS,
                CapabilityKind.FILE_READ_WRITE,
                "capabilities.file_io",
                line,
                stripped,
                loc,
                basis,
            )
    return results


def _match_group(
    results: list[Capability],
    patterns: tuple[tuple[str, re.Pattern[str]], ...],
    kind: CapabilityKind,
    detector_id: str,
    line: str,
    stripped: str,
    location: SourceLocation,
    basis: ObservationBasis,
) -> None:
    for label, pattern in patterns:
        match = pattern.search(line)
        if not match:
            continue
        value = match.group(0).strip() if label == "env_secret" else label
        ev = make_evidence(
            detector_id=detector_id,
            location=location,
            category=kind.value,
            snippet=stripped,
            attributes={"value": value, "basis": basis.value},
            confidence=EvidenceConfidence.HIGH
            if basis is ObservationBasis.SCRIPT
            else EvidenceConfidence.MEDIUM,
            provenance="static:capabilities",
        )
        results.append(
            Capability(
                kind=kind,
                value=value,
                basis=basis,
                location=location,
                evidence=ev,
            )
        )
