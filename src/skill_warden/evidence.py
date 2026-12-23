"""Shared evidence representation, distinct from security findings."""

from __future__ import annotations

import hashlib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum

from skill_warden.redact import excerpt as bound_excerpt
from skill_warden.redact import redact


class EvidenceConfidence(StrEnum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


@dataclass(frozen=True)
class SourceLocation:
    """Package-relative location inside a reviewed skill."""

    file: str
    start_line: int | None = None
    end_line: int | None = None

    def format(self) -> str:
        if self.start_line is None:
            return self.file
        if self.end_line is not None and self.end_line != self.start_line:
            return f"{self.file}:{self.start_line}-{self.end_line}"
        return f"{self.file}:{self.start_line}"


@dataclass(frozen=True)
class Evidence:
    """An observable static fact extracted from a skill package.

    Evidence is distinct from a security Finding: an external URL or shell command
    is neutral evidence until policy or change comparison interprets it.
    """

    evidence_id: str
    detector_id: str
    location: SourceLocation
    category: str
    snippet: str
    attributes: tuple[tuple[str, str], ...]
    confidence: EvidenceConfidence
    provenance: str

    def attr_dict(self) -> dict[str, str]:
        return dict(self.attributes)

    def stable_key(self) -> tuple[str, str, str, tuple[tuple[str, str], ...]]:
        """Line-number-independent key for version comparison."""
        return (self.detector_id, self.category, self.location.file, self.attributes)


def make_evidence(
    *,
    detector_id: str,
    location: SourceLocation,
    category: str,
    snippet: str,
    attributes: Mapping[str, str] | None = None,
    confidence: EvidenceConfidence = EvidenceConfidence.HIGH,
    provenance: str = "static",
    secrets: Sequence[str] = (),
) -> Evidence:
    """Create a bounded, redacted Evidence record with a deterministic line-independent ID."""
    cleaned = bound_excerpt(redact(snippet.strip(), list(secrets)))
    normalized_attrs = tuple(sorted((str(k), str(v)) for k, v in (attributes or {}).items()))
    digest_input = "\0".join(
        [
            detector_id,
            category,
            location.file,
            *(f"{k}={v}" for k, v in normalized_attrs),
            cleaned,
        ]
    )
    evidence_id = hashlib.sha256(digest_input.encode("utf-8")).hexdigest()[:16]
    return Evidence(
        evidence_id=evidence_id,
        detector_id=detector_id,
        location=location,
        category=category,
        snippet=cleaned,
        attributes=normalized_attrs,
        confidence=confidence,
        provenance=provenance,
    )
