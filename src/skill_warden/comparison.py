"""Pure domain version comparison engine.

Operates strictly on domain snapshots and analysis results, with no dependency on
Git, CLI, SQLite, terminal formatting, or model-provider APIs.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Literal

from skill_warden.capabilities import Capability
from skill_warden.evidence import SourceLocation
from skill_warden.models import Approval, Finding, Severity, StageResult
from skill_warden.references import FileReference, ReferenceStatus
from skill_warden.snapshot import PackageSnapshot, SnapshotFile

FileChangeKind = Literal[
    "added",
    "removed",
    "modified",
    "executable_changed",
    "binary_changed",
    "unchanged",
]
ReferenceChangeKind = Literal[
    "referenced_helper_changed",
    "new_helper_referenced",
    "reference_removed",
    "supporting_doc_changed",
    "referenced_file_disappeared",
    "unreferenced_file_became_relevant",
]
_COMPLETE_STATUSES = frozenset({"ok", "complete"})
_UNRESOLVED_SEVERITIES = frozenset(
    {Severity.MEDIUM, Severity.HIGH, Severity.CRITICAL, Severity.ERROR}
)


@dataclass(frozen=True)
class AnalysisProfile:
    """Scanner and policy configuration used to produce an AnalyzedSnapshot."""

    tool_version: str
    rules_sha256: str
    semgrep_version: str = "unknown"
    stages: frozenset[str] = frozenset({"static"})


@dataclass(frozen=True)
class AnalyzedSnapshot:
    """A PackageSnapshot paired with its static analysis outputs."""

    snapshot: PackageSnapshot
    findings: tuple[Finding, ...] = ()
    capabilities: tuple[Capability, ...] = ()
    references: tuple[FileReference, ...] = ()
    stage_results: tuple[StageResult, ...] = ()
    profile: AnalysisProfile | None = None
    approval: Approval | None = None


@dataclass(frozen=True)
class FileDiff:
    """File-level difference between two package snapshots."""

    relpath: str
    status: FileChangeKind
    before_sha256: str | None
    after_sha256: str | None
    before_executable: bool | None
    after_executable: bool | None
    before_kind: str | None
    after_kind: str | None


@dataclass(frozen=True)
class ReferenceChange:
    """Change to an instruction-to-file or supporting-document relationship."""

    kind: ReferenceChangeKind
    source_file: str
    target_path: str
    source_location: SourceLocation
    target_location: SourceLocation | None
    detail: str


@dataclass(frozen=True)
class ApprovalStatus:
    """How exact-content approvals behave across the comparison."""

    previous_valid: bool
    candidate_valid: bool
    invalidated_by_content_change: bool
    invalidated_by_rule_change: bool
    unapproved_existing_findings: tuple[Finding, ...]
    detail: str


@dataclass(frozen=True)
class ComparisonResult:
    """Structured comparison between a previous and candidate skill package."""

    skill_id: str
    before_hash: str | None
    after_hash: str | None
    before_revision: str | None
    after_revision: str | None
    unchanged: bool
    file_diffs: tuple[FileDiff, ...]
    new_capabilities: tuple[Capability, ...]
    removed_capabilities: tuple[Capability, ...]
    existing_capabilities: tuple[Capability, ...]
    new_findings: tuple[Finding, ...]
    findings_no_longer_detected: tuple[Finding, ...]
    existing_findings: tuple[Finding, ...]
    reference_changes: tuple[ReferenceChange, ...]
    approval_status: ApprovalStatus | None
    profile_compatible: bool
    profile_warnings: tuple[str, ...]
    analysis_complete: bool
    coverage_notes: tuple[str, ...]


def compare_packages(
    before: AnalyzedSnapshot,
    after: AnalyzedSnapshot,
) -> ComparisonResult:
    """Compare two analyzed skill packages purely over domain objects."""
    file_diffs = _compare_files(before.snapshot.files, after.snapshot.files)
    unchanged = (
        before.snapshot.content_sha256 is not None
        and before.snapshot.content_sha256 == after.snapshot.content_sha256
        and all(diff.status == "unchanged" for diff in file_diffs)
    )

    new_caps, removed_caps, existing_caps = _diff_capabilities(
        before.capabilities, after.capabilities
    )
    new_findings, gone_findings, existing_findings = _diff_findings(
        _real_findings(before.findings), _real_findings(after.findings)
    )
    ref_changes = _compare_references(before, after, file_diffs)
    profile_compatible, profile_warnings = _check_profiles(before.profile, after.profile)
    analysis_complete, coverage_notes = _check_completeness(before, after)
    approval_status = _evaluate_approvals(
        before,
        after,
        new_findings=new_findings,
        existing_findings=existing_findings,
        profile_compatible=profile_compatible,
    )

    return ComparisonResult(
        skill_id=after.snapshot.skill_id or before.snapshot.skill_id,
        before_hash=before.snapshot.content_sha256,
        after_hash=after.snapshot.content_sha256,
        before_revision=before.snapshot.revision,
        after_revision=after.snapshot.revision,
        unchanged=unchanged,
        file_diffs=file_diffs,
        new_capabilities=new_caps,
        removed_capabilities=removed_caps,
        existing_capabilities=existing_caps,
        new_findings=new_findings,
        findings_no_longer_detected=gone_findings,
        existing_findings=existing_findings,
        reference_changes=ref_changes,
        approval_status=approval_status,
        profile_compatible=profile_compatible,
        profile_warnings=profile_warnings,
        analysis_complete=analysis_complete,
        coverage_notes=coverage_notes,
    )


def _compare_files(
    before_files: Sequence[SnapshotFile],
    after_files: Sequence[SnapshotFile],
) -> tuple[FileDiff, ...]:
    bmap = {item.relpath: item for item in before_files}
    amap = {item.relpath: item for item in after_files}
    diffs: list[FileDiff] = []
    for rel in sorted(set(bmap) | set(amap)):
        b = bmap.get(rel)
        a = amap.get(rel)
        if b is None and a is not None:
            diffs.append(
                FileDiff(rel, "added", None, a.sha256, None, a.executable, None, a.kind)
            )
        elif a is None and b is not None:
            diffs.append(
                FileDiff(rel, "removed", b.sha256, None, b.executable, None, b.kind, None)
            )
        elif b is not None and a is not None:
            if b.sha256 == a.sha256 and b.executable == a.executable:
                status: FileChangeKind = "unchanged"
            elif b.sha256 == a.sha256 and b.executable != a.executable:
                status = "executable_changed"
            elif b.kind == "binary" or a.kind == "binary":
                status = "binary_changed"
            else:
                status = "modified"
            diffs.append(
                FileDiff(rel, status, b.sha256, a.sha256, b.executable, a.executable, b.kind, a.kind)
            )
    return tuple(diffs)


def _diff_capabilities(
    before: Sequence[Capability],
    after: Sequence[Capability],
) -> tuple[tuple[Capability, ...], tuple[Capability, ...], tuple[Capability, ...]]:
    before_counts = Counter(item.identity() for item in before)
    after_counts = Counter(item.identity() for item in after)

    new_caps: list[Capability] = []
    existing_caps: list[Capability] = []
    seen_after: Counter[tuple[str, str, str, str]] = Counter()
    for cap in after:
        key = cap.identity()
        seen_after[key] += 1
        if seen_after[key] <= before_counts[key]:
            existing_caps.append(cap)
        else:
            new_caps.append(cap)

    removed_caps: list[Capability] = []
    seen_before: Counter[tuple[str, str, str, str]] = Counter()
    for cap in before:
        key = cap.identity()
        seen_before[key] += 1
        if seen_before[key] > after_counts[key]:
            removed_caps.append(cap)

    return tuple(new_caps), tuple(removed_caps), tuple(existing_caps)


def _finding_key(finding: Finding) -> tuple[str, str, str, str, str]:
    return (
        finding.source.value,
        finding.rule_id,
        finding.severity.value,
        finding.file,
        finding.evidence_hash,
    )


def _real_findings(findings: Sequence[Finding]) -> tuple[Finding, ...]:
    return tuple(
        item
        for item in findings
        if item.rule_id not in {"semgrep.ok", "reader.ok", "jail.ok"}
    )


def _diff_findings(
    before: Sequence[Finding],
    after: Sequence[Finding],
) -> tuple[tuple[Finding, ...], tuple[Finding, ...], tuple[Finding, ...]]:
    before_counts = Counter(_finding_key(item) for item in before)
    after_counts = Counter(_finding_key(item) for item in after)

    new_items: list[Finding] = []
    existing_items: list[Finding] = []
    seen_after: Counter[tuple[str, str, str, str, str]] = Counter()
    for item in after:
        key = _finding_key(item)
        seen_after[key] += 1
        if seen_after[key] <= before_counts[key]:
            existing_items.append(item)
        else:
            new_items.append(item)

    gone_items: list[Finding] = []
    seen_before: Counter[tuple[str, str, str, str, str]] = Counter()
    for item in before:
        key = _finding_key(item)
        seen_before[key] += 1
        if seen_before[key] > after_counts[key]:
            gone_items.append(item)

    return tuple(new_items), tuple(gone_items), tuple(existing_items)


def _compare_references(
    before: AnalyzedSnapshot,
    after: AnalyzedSnapshot,
    file_diffs: Sequence[FileDiff],
) -> tuple[ReferenceChange, ...]:
    diff_by_path = {item.relpath: item for item in file_diffs}
    before_files = set(before.snapshot.file_map())
    after_files = set(after.snapshot.file_map())

    before_resolved = {
        (ref.source_file, ref.target_path): ref
        for ref in before.references
        if ref.status is ReferenceStatus.RESOLVED
    }
    after_resolved = {
        (ref.source_file, ref.target_path): ref
        for ref in after.references
        if ref.status is ReferenceStatus.RESOLVED
    }
    before_targets = {target for _src, target in before_resolved}

    changes: list[ReferenceChange] = []

    for key, ref in sorted(after_resolved.items()):
        src, target = key
        if key not in before_resolved:
            if target in before_files and target not in before_targets:
                changes.append(
                    ReferenceChange(
                        kind="unreferenced_file_became_relevant",
                        source_file=src,
                        target_path=target,
                        source_location=ref.location,
                        target_location=SourceLocation(target),
                        detail=f"Previously unreferenced file {target} is now referenced from {src}",
                    )
                )
            else:
                changes.append(
                    ReferenceChange(
                        kind="new_helper_referenced",
                        source_file=src,
                        target_path=target,
                        source_location=ref.location,
                        target_location=SourceLocation(target),
                        detail=f"New reference to {target} from {src}",
                    )
                )
        diff = diff_by_path.get(target)
        if (
            diff is not None
            and diff.status in {"modified", "executable_changed", "binary_changed"}
            and not _is_markdown(target)
        ):
                changes.append(
                    ReferenceChange(
                        kind="referenced_helper_changed",
                        source_file=src,
                        target_path=target,
                        source_location=ref.location,
                        target_location=SourceLocation(target),
                        detail=f"Referenced helper {target} ({diff.status}) referenced from {src}",
                    )
                )

    for key, ref in sorted(before_resolved.items()):
        src, target = key
        if key not in after_resolved:
            if target not in after_files:
                changes.append(
                    ReferenceChange(
                        kind="referenced_file_disappeared",
                        source_file=src,
                        target_path=target,
                        source_location=ref.location,
                        target_location=None,
                        detail=f"Previously referenced file {target} was removed",
                    )
                )
            else:
                changes.append(
                    ReferenceChange(
                        kind="reference_removed",
                        source_file=src,
                        target_path=target,
                        source_location=ref.location,
                        target_location=SourceLocation(target),
                        detail=f"Reference to {target} removed from {src}",
                    )
                )

    for diff in file_diffs:
        if diff.relpath == "SKILL.md" or diff.status == "unchanged":
            continue
        if _is_markdown(diff.relpath):
            changes.append(
                ReferenceChange(
                    kind="supporting_doc_changed",
                    source_file=diff.relpath,
                    target_path=diff.relpath,
                    source_location=SourceLocation(diff.relpath),
                    target_location=SourceLocation(diff.relpath),
                    detail=f"Supporting document {diff.relpath} ({diff.status})",
                )
            )

    return tuple(changes)


def _is_markdown(relpath: str) -> bool:
    return PurePosixPath(relpath).suffix.lower() in {".md", ".markdown"}


def _check_profiles(
    before: AnalysisProfile | None,
    after: AnalysisProfile | None,
) -> tuple[bool, tuple[str, ...]]:
    warnings: list[str] = []
    if before is None or after is None:
        warnings.append("analysis profile missing for one or both snapshots")
        return False, tuple(warnings)
    if before.rules_sha256 != after.rules_sha256:
        warnings.append("bundled rule hashes differ between compared snapshots")
    if before.semgrep_version != after.semgrep_version:
        warnings.append(
            f"semgrep version differs ({before.semgrep_version} vs {after.semgrep_version})"
        )
    if before.stages != after.stages:
        warnings.append("analyzed stages differ between compared snapshots")
    return len(warnings) == 0, tuple(warnings)


def _check_completeness(
    before: AnalyzedSnapshot,
    after: AnalyzedSnapshot,
) -> tuple[bool, tuple[str, ...]]:
    notes: list[str] = []
    complete = True
    for label, item in (("previous", before), ("candidate", after)):
        for note in item.snapshot.limitations:
            notes.append(f"{label}: {note}")
        if item.snapshot.content_sha256 is None:
            complete = False
            notes.append(f"{label}: package hash unavailable due to intake errors")
        for stage in item.stage_results:
            if stage.requested and stage.status not in _COMPLETE_STATUSES:
                complete = False
                notes.append(f"{label}: stage {stage.stage} is {stage.status}")
            if stage.unsupported_targets:
                notes.append(
                    f"{label}: {len(stage.unsupported_targets)} unsupported target(s) in {stage.stage}"
                )
    return complete, tuple(dict.fromkeys(notes))


def _evaluate_approvals(
    before: AnalyzedSnapshot,
    after: AnalyzedSnapshot,
    *,
    new_findings: Sequence[Finding],
    existing_findings: Sequence[Finding],
    profile_compatible: bool,
) -> ApprovalStatus | None:
    prev_ap = before.approval
    cand_ap = after.approval
    if prev_ap is None and cand_ap is None:
        return None
    prev_valid = (
        prev_ap is not None
        and before.snapshot.content_sha256 is not None
        and prev_ap.hash_version == 2
        and prev_ap.content_sha256 == before.snapshot.content_sha256
    )
    cand_valid = (
        cand_ap is not None
        and after.snapshot.content_sha256 is not None
        and cand_ap.hash_version == 2
        and cand_ap.content_sha256 == after.snapshot.content_sha256
    )
    content_changed = before.snapshot.content_sha256 != after.snapshot.content_sha256
    invalidated_content = prev_valid and content_changed and not cand_valid

    accepted = cand_ap.accepted if cand_valid and cand_ap is not None else frozenset()
    invalidated_rules = (
        not content_changed
        and not profile_compatible
        and any(
            item.severity in _UNRESOLVED_SEVERITIES and item.rule_id not in accepted
            for item in new_findings
        )
    )
    unapproved_existing = tuple(
        item
        for item in existing_findings
        if item.severity in _UNRESOLVED_SEVERITIES
        and (item.severity is Severity.ERROR or item.rule_id not in accepted)
    )

    if invalidated_content:
        detail = "Previous exact-hash approval invalidated by package content change"
    elif invalidated_rules:
        detail = "New findings from updated rules are not covered by existing approval"
    elif cand_valid:
        detail = "Candidate has a valid exact-hash approval"
    else:
        detail = "No valid approval for candidate"

    return ApprovalStatus(
        previous_valid=prev_valid,
        candidate_valid=cand_valid,
        invalidated_by_content_change=invalidated_content,
        invalidated_by_rule_change=invalidated_rules,
        unapproved_existing_findings=unapproved_existing,
        detail=detail,
    )
