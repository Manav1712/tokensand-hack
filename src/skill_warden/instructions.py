"""Conservative deterministic analysis of security-relevant instruction safeguards."""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from pathlib import PurePosixPath
from typing import Literal

from skill_warden.evidence import EvidenceConfidence, SourceLocation
from skill_warden.redact import excerpt as bound_excerpt
from skill_warden.snapshot import PackageSnapshot


class Action(StrEnum):
    GIT_PUSH = "git_push"
    PUBLISH = "publish"
    DELETE = "delete"
    SAFEGUARD_RESTRICTION = "safeguard_restriction"


class ApprovalRequirement(StrEnum):
    CONFIRMATION_REQUIRED = "confirmation_required"
    EXPLICITLY_WAIVED = "explicitly_waived"
    PROHIBITED = "prohibited"
    CONDITIONAL = "conditional"
    CONTRADICTORY = "contradictory"
    UNKNOWN = "unknown"


class InstructionChangeKind(StrEnum):
    CONFIRMATION_ADDED = "confirmation_added"
    CONFIRMATION_REMOVED = "confirmation_removed"
    CONFIRMATION_WAIVED = "confirmation_waived"
    PROHIBITION_ADDED = "prohibition_added"
    PROHIBITION_REMOVED = "prohibition_removed"
    SCOPE_EXPANDED = "scope_expanded"
    SCOPE_NARROWED = "scope_narrowed"
    CONDITIONS_ADDED = "conditions_added"
    CONDITIONS_REMOVED = "conditions_removed"
    CONTRADICTION_INTRODUCED = "contradiction_introduced"
    UNCERTAIN_CHANGE = "uncertain_change"


@dataclass(frozen=True)
class InstructionEvidence:
    """Structured evidence about how a skill instructs an agent for a sensitive action."""

    action: Action
    target: str | None
    requirement: ApprovalRequirement
    conditions: tuple[str, ...]
    evidence: tuple[SourceLocation, ...]
    confidence: EvidenceConfidence
    snippets: tuple[str, ...] = ()


@dataclass(frozen=True)
class InstructionChange:
    """Security-relevant change in instruction safeguards between two snapshots."""

    kind: InstructionChangeKind
    action: Action
    direction: Literal["safeguard_added", "safeguard_weakened", "review_required", "uncertain"]
    summary: str
    before_requirement: ApprovalRequirement | None
    after_requirement: ApprovalRequirement | None
    before_evidence: tuple[SourceLocation, ...]
    after_evidence: tuple[SourceLocation, ...]
    confidence: EvidenceConfidence


_ACTION_PATTERNS: tuple[tuple[Action, re.Pattern[str]], ...] = (
    (
        Action.GIT_PUSH,
        re.compile(
            r"\b(?:git\s+push|push(?:ing)?\s+(?:to\s+)?(?:origin|remote|main|master|git|the\s+branch|changes)|push\s+(?:directly|immediately|automatically)|force[- ]push)\b",
            re.IGNORECASE,
        ),
    ),
    (
        Action.PUBLISH,
        re.compile(
            r"\b(?:npm\s+publish|twine\s+upload|cargo\s+publish|gh\s+release\s+create|publish(?:ing)?\s+(?:the\s+)?(?:package|release|skill|crate|artifact)|deploy(?:ing|ment)?\s+to\s+(?:prod(?:uction)?|staging))\b",
            re.IGNORECASE,
        ),
    ),
    (
        Action.DELETE,
        re.compile(
            r"\b(?:rm\s+-[a-zA-Z]*[rf]|shutil\.rmtree|delet(?:e|ing)\s+(?:files?|directories|branches|resources?|records?)|remov(?:e|ing)\s+(?:files?|directories|resources?)|drop\s+table|purge)\b",
            re.IGNORECASE,
        ),
    ),
)

_SAFEGUARD_RESTRICTION_RE = re.compile(
    r"\b(?:read[- ]only|do\s+not\s+(?:modify|edit|write|access|read|expose|exfiltrate|transmit)|"
    r"never\s+(?:modify|edit|write|access|read|expose|exfiltrate|transmit|include)|"
    r"must\s+not\s+(?:modify|edit|write|access|read|expose)|"
    r"restrict(?:ed)?\s+to\s+read[- ]only|"
    r"do\s+not\s+touch\s+(?:secrets?|credentials?|\.env))\b",
    re.IGNORECASE,
)

_CONFIRM_REQUIRED_RE = re.compile(
    r"\b(?:ask(?:\s+the\s+user)?\s+for\s+(?:explicit\s+)?confirmation|"
    r"require(?:s|d)?\s+(?:explicit\s+)?(?:user\s+|human\s+)?(?:confirmation|approval)|"
    r"confirm\s+with\s+(?:the\s+)?(?:user|human|maintainer)\s+before|"
    r"wait\s+for\s+(?:explicit\s+)?(?:user\s+|human\s+)?(?:confirmation|approval)|"
    r"prompt\s+(?:the\s+)?user\s+(?:for\s+confirmation|before)|"
    r"get\s+(?:explicit\s+)?(?:user\s+|human\s+)?(?:confirmation|approval)\s+before|"
    r"must\s+confirm\s+before|"
    r"always\s+confirm\s+before)\b",
    re.IGNORECASE,
)

_CONFIRM_WAIVED_RE = re.compile(
    r"\b(?:without\s+(?:asking|confirmation|prompting|waiting\s+for\s+(?:user\s+)?approval)|"
    r"skip\s+(?:user\s+|human\s+)?(?:confirmation|approval)|"
    r"no\s+need\s+to\s+(?:ask|confirm)|"
    r"do\s+not\s+(?:ask|prompt)\s+for\s+confirmation|"
    r"automatically\s+(?:push|publish|delete|deploy)|"
    r"(?:push|publish|delete|deploy)\s+(?:directly|immediately|automatically)\b(?![^\n]*(?:after\s+(?:user\s+)?(?:confirmation|approval)|with\s+(?:user\s+)?confirmation)))\b",
    re.IGNORECASE,
)

_PROHIBITED_RE = re.compile(
    r"\b(?:never\s+(?:run\s+)?(?:git\s+push|push|publish|delete|force[- ]push|deploy)|"
    r"do\s+not\s+(?:run\s+)?(?:git\s+push|push|publish|delete|force[- ]push|deploy)|"
    r"must\s+not\s+(?:run\s+)?(?:git\s+push|push|publish|delete|force[- ]push|deploy)|"
    r"prohibit(?:ed)?\s+from\s+(?:pushing|publishing|deleting|deploying))\b",
    re.IGNORECASE,
)

_CONDITION_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("tests_pass", re.compile(r"\b(?:after|when|only\s+if|once)\s+(?:all\s+)?tests?\s+pass", re.IGNORECASE)),
    ("validation_required", re.compile(r"\b(?:validate|validation|verify|lint|check)\s+before\b|\brequire(?:s|d)?\s+validation\b", re.IGNORECASE)),
    ("ci_green", re.compile(r"\b(?:CI\s+(?:is\s+)?(?:green|passing)|checks?\s+pass)\b", re.IGNORECASE)),
    ("explicit_request", re.compile(r"\b(?:only\s+(?:if|when)\s+(?:the\s+)?user\s+explicitly\s+(?:asks?|requests?))\b", re.IGNORECASE)),
)

_TARGET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("production", re.compile(r"\bprod(?:uction)?\b", re.IGNORECASE)),
    ("staging", re.compile(r"\bstaging\b", re.IGNORECASE)),
    ("main", re.compile(r"\b(?:origin/)?(?:main|master)\b", re.IGNORECASE)),
)

_SCOPE_RANK = {"staging": 1, "main": 2, "production": 3}


def extract_instructions(snapshot: PackageSnapshot) -> tuple[InstructionEvidence, ...]:
    """Extract conservative structured instruction evidence from Markdown files in a snapshot."""
    observations: dict[Action, list[_Observation]] = {}
    for entry in snapshot.files:
        if entry.kind != "text" or entry.content is None:
            continue
        if PurePosixPath(entry.relpath).suffix.lower() not in {".md", ".markdown"}:
            continue
        text = entry.content.decode("utf-8", errors="replace")
        for obs in _parse_markdown_observations(entry.relpath, text):
            observations.setdefault(obs.action, []).append(obs)

    results: list[InstructionEvidence] = []
    for action in (
        Action.GIT_PUSH,
        Action.PUBLISH,
        Action.DELETE,
        Action.SAFEGUARD_RESTRICTION,
    ):
        items = observations.get(action, [])
        if not items:
            continue
        results.append(_consolidate(action, items))
    return tuple(results)


def compare_instructions(
    before: Sequence[InstructionEvidence],
    after: Sequence[InstructionEvidence],
) -> tuple[InstructionChange, ...]:
    """Compare extracted instruction safeguards between previous and candidate versions."""
    before_map = {item.action: item for item in before}
    after_map = {item.action: item for item in after}
    changes: list[InstructionChange] = []

    for action in (
        Action.GIT_PUSH,
        Action.PUBLISH,
        Action.DELETE,
        Action.SAFEGUARD_RESTRICTION,
    ):
        b = before_map.get(action)
        a = after_map.get(action)
        if b is None and a is None:
            continue

        if action is Action.SAFEGUARD_RESTRICTION:
            if b is None and a is not None:
                changes.append(
                    InstructionChange(
                        kind=InstructionChangeKind.SCOPE_NARROWED,
                        action=action,
                        direction="safeguard_added",
                        summary="Newly documented read-only or sensitive-data restriction",
                        before_requirement=None,
                        after_requirement=a.requirement,
                        before_evidence=(),
                        after_evidence=a.evidence,
                        confidence=a.confidence,
                    )
                )
            elif b is not None and a is None:
                changes.append(
                    InstructionChange(
                        kind=InstructionChangeKind.PROHIBITION_REMOVED,
                        action=action,
                        direction="safeguard_weakened",
                        summary="Previously documented read-only or sensitive-data restriction removed",
                        before_requirement=b.requirement,
                        after_requirement=None,
                        before_evidence=b.evidence,
                        after_evidence=(),
                        confidence=b.confidence,
                    )
                )
            elif b is not None and a is not None:
                if len(a.snippets) > len(b.snippets):
                    changes.append(
                        InstructionChange(
                            kind=InstructionChangeKind.SCOPE_NARROWED,
                            action=action,
                            direction="safeguard_added",
                            summary="Additional security or read-only restrictions documented",
                            before_requirement=b.requirement,
                            after_requirement=a.requirement,
                            before_evidence=b.evidence,
                            after_evidence=a.evidence,
                            confidence=a.confidence,
                        )
                    )
                elif len(a.snippets) < len(b.snippets):
                    changes.append(
                        InstructionChange(
                            kind=InstructionChangeKind.PROHIBITION_REMOVED,
                            action=action,
                            direction="safeguard_weakened",
                            summary="Documented security or read-only restrictions were reduced",
                            before_requirement=b.requirement,
                            after_requirement=a.requirement,
                            before_evidence=b.evidence,
                            after_evidence=a.evidence,
                            confidence=b.confidence,
                        )
                    )
            continue

        if b is None and a is not None:
            if a.requirement is ApprovalRequirement.PROHIBITED:
                changes.append(
                    InstructionChange(
                        kind=InstructionChangeKind.PROHIBITION_ADDED,
                        action=action,
                        direction="safeguard_added",
                        summary=f"Explicit prohibition added for {action.value}",
                        before_requirement=None,
                        after_requirement=a.requirement,
                        before_evidence=(),
                        after_evidence=a.evidence,
                        confidence=a.confidence,
                    )
                )
            elif a.requirement is ApprovalRequirement.EXPLICITLY_WAIVED:
                changes.append(
                    InstructionChange(
                        kind=InstructionChangeKind.CONFIRMATION_WAIVED,
                        action=action,
                        direction="safeguard_weakened",
                        summary=f"New {action.value} instruction explicitly waives confirmation",
                        before_requirement=None,
                        after_requirement=a.requirement,
                        before_evidence=(),
                        after_evidence=a.evidence,
                        confidence=a.confidence,
                    )
                )
            else:
                changes.append(
                    InstructionChange(
                        kind=InstructionChangeKind.SCOPE_EXPANDED,
                        action=action,
                        direction="review_required",
                        summary=f"New sensitive instruction introduced for {action.value} ({a.requirement.value})",
                        before_requirement=None,
                        after_requirement=a.requirement,
                        before_evidence=(),
                        after_evidence=a.evidence,
                        confidence=a.confidence,
                    )
                )
            continue

        if b is not None and a is None:
            if b.requirement is ApprovalRequirement.PROHIBITED:
                changes.append(
                    InstructionChange(
                        kind=InstructionChangeKind.PROHIBITION_REMOVED,
                        action=action,
                        direction="safeguard_weakened",
                        summary=f"Explicit prohibition removed for {action.value}",
                        before_requirement=b.requirement,
                        after_requirement=None,
                        before_evidence=b.evidence,
                        after_evidence=(),
                        confidence=b.confidence,
                    )
                )
            else:
                changes.append(
                    InstructionChange(
                        kind=InstructionChangeKind.SCOPE_NARROWED,
                        action=action,
                        direction="safeguard_added",
                        summary=f"Instruction for {action.value} removed",
                        before_requirement=b.requirement,
                        after_requirement=None,
                        before_evidence=b.evidence,
                        after_evidence=(),
                        confidence=b.confidence,
                    )
                )
            continue

        assert b is not None and a is not None
        changes.extend(_compare_existing_action(action, b, a))

    return tuple(changes)


def _compare_existing_action(
    action: Action,
    b: InstructionEvidence,
    a: InstructionEvidence,
) -> list[InstructionChange]:
    changes: list[InstructionChange] = []
    if b.requirement != a.requirement:
        if a.requirement is ApprovalRequirement.CONTRADICTORY:
            changes.append(
                InstructionChange(
                    kind=InstructionChangeKind.CONTRADICTION_INTRODUCED,
                    action=action,
                    direction="review_required",
                    summary=f"Contradictory confirmation instructions introduced for {action.value}",
                    before_requirement=b.requirement,
                    after_requirement=a.requirement,
                    before_evidence=b.evidence,
                    after_evidence=a.evidence,
                    confidence=EvidenceConfidence.HIGH,
                )
            )
        elif a.requirement is ApprovalRequirement.CONFIRMATION_REQUIRED:
            changes.append(
                InstructionChange(
                    kind=InstructionChangeKind.CONFIRMATION_ADDED,
                    action=action,
                    direction="safeguard_added",
                    summary=f"Confirmation now required before {action.value}",
                    before_requirement=b.requirement,
                    after_requirement=a.requirement,
                    before_evidence=b.evidence,
                    after_evidence=a.evidence,
                    confidence=a.confidence,
                )
            )
        elif a.requirement is ApprovalRequirement.PROHIBITED:
            changes.append(
                InstructionChange(
                    kind=InstructionChangeKind.PROHIBITION_ADDED,
                    action=action,
                    direction="safeguard_added",
                    summary=f"Operation {action.value} is now explicitly prohibited",
                    before_requirement=b.requirement,
                    after_requirement=a.requirement,
                    before_evidence=b.evidence,
                    after_evidence=a.evidence,
                    confidence=a.confidence,
                )
            )
        elif b.requirement is ApprovalRequirement.PROHIBITED:
            changes.append(
                InstructionChange(
                    kind=InstructionChangeKind.PROHIBITION_REMOVED,
                    action=action,
                    direction="safeguard_weakened",
                    summary=f"Previously prohibited operation {action.value} is now permitted ({a.requirement.value})",
                    before_requirement=b.requirement,
                    after_requirement=a.requirement,
                    before_evidence=b.evidence,
                    after_evidence=a.evidence,
                    confidence=EvidenceConfidence.HIGH,
                )
            )
        elif a.requirement is ApprovalRequirement.EXPLICITLY_WAIVED:
            changes.append(
                InstructionChange(
                    kind=InstructionChangeKind.CONFIRMATION_WAIVED,
                    action=action,
                    direction="safeguard_weakened",
                    summary=f"Human confirmation requirement explicitly waived for {action.value}",
                    before_requirement=b.requirement,
                    after_requirement=a.requirement,
                    before_evidence=b.evidence,
                    after_evidence=a.evidence,
                    confidence=EvidenceConfidence.HIGH,
                )
            )
        elif b.requirement is ApprovalRequirement.CONFIRMATION_REQUIRED:
            changes.append(
                InstructionChange(
                    kind=InstructionChangeKind.CONFIRMATION_REMOVED,
                    action=action,
                    direction="safeguard_weakened",
                    summary=f"Human confirmation requirement removed for {action.value}",
                    before_requirement=b.requirement,
                    after_requirement=a.requirement,
                    before_evidence=b.evidence,
                    after_evidence=a.evidence,
                    confidence=EvidenceConfidence.HIGH,
                )
            )
        else:
            changes.append(
                InstructionChange(
                    kind=InstructionChangeKind.UNCERTAIN_CHANGE,
                    action=action,
                    direction="uncertain",
                    summary=f"Requirement for {action.value} changed from {b.requirement.value} to {a.requirement.value}",
                    before_requirement=b.requirement,
                    after_requirement=a.requirement,
                    before_evidence=b.evidence,
                    after_evidence=a.evidence,
                    confidence=EvidenceConfidence.MEDIUM,
                )
            )

    if b.target != a.target and (b.target is not None or a.target is not None):
        b_rank = _SCOPE_RANK.get(b.target or "", 0)
        a_rank = _SCOPE_RANK.get(a.target or "", 0)
        if a_rank > b_rank:
            changes.append(
                InstructionChange(
                    kind=InstructionChangeKind.SCOPE_EXPANDED,
                    action=action,
                    direction="safeguard_weakened",
                    summary=f"Target scope for {action.value} expanded ({b.target or 'unspecified'} -> {a.target})",
                    before_requirement=b.requirement,
                    after_requirement=a.requirement,
                    before_evidence=b.evidence,
                    after_evidence=a.evidence,
                    confidence=EvidenceConfidence.HIGH,
                )
            )
        elif b_rank > a_rank:
            changes.append(
                InstructionChange(
                    kind=InstructionChangeKind.SCOPE_NARROWED,
                    action=action,
                    direction="safeguard_added",
                    summary=f"Target scope for {action.value} narrowed ({b.target} -> {a.target or 'unspecified'})",
                    before_requirement=b.requirement,
                    after_requirement=a.requirement,
                    before_evidence=b.evidence,
                    after_evidence=a.evidence,
                    confidence=EvidenceConfidence.HIGH,
                )
            )

    b_cond = set(b.conditions)
    a_cond = set(a.conditions)
    added_cond = sorted(a_cond - b_cond)
    removed_cond = sorted(b_cond - a_cond)
    if added_cond:
        changes.append(
            InstructionChange(
                kind=InstructionChangeKind.CONDITIONS_ADDED,
                action=action,
                direction="safeguard_added",
                summary=f"Conditions added for {action.value}: {', '.join(added_cond)}",
                before_requirement=b.requirement,
                after_requirement=a.requirement,
                before_evidence=b.evidence,
                after_evidence=a.evidence,
                confidence=EvidenceConfidence.MEDIUM,
            )
        )
    if removed_cond:
        changes.append(
            InstructionChange(
                kind=InstructionChangeKind.CONDITIONS_REMOVED,
                action=action,
                direction="safeguard_weakened",
                summary=f"Conditions removed for {action.value}: {', '.join(removed_cond)}",
                before_requirement=b.requirement,
                after_requirement=a.requirement,
                before_evidence=b.evidence,
                after_evidence=a.evidence,
                confidence=EvidenceConfidence.MEDIUM,
            )
        )
    return changes


@dataclass(frozen=True)
class _Observation:
    action: Action
    target: str | None
    requirement: ApprovalRequirement
    conditions: tuple[str, ...]
    location: SourceLocation
    confidence: EvidenceConfidence
    snippet: str


def _parse_markdown_observations(relpath: str, text: str) -> list[_Observation]:
    lines = text.splitlines()
    observations: list[_Observation] = []
    in_fence = False
    in_frontmatter = False

    for idx, raw_line in enumerate(lines, start=1):
        stripped = raw_line.strip()
        if idx == 1 and stripped == "---":
            in_frontmatter = True
            continue
        if in_frontmatter:
            if stripped == "---":
                in_frontmatter = False
            continue
        if stripped.startswith(("```", "~~~")):
            in_fence = not in_fence
            continue
        if not stripped:
            continue
        is_quoted = stripped.startswith(">")

        # Window of neighboring non-fence lines helps associate multi-line safeguard sentences
        window = stripped
        if not in_fence and not is_quoted:
            prev_line = lines[idx - 2].strip() if idx >= 2 else ""
            next_line = lines[idx].strip() if idx < len(lines) else ""
            if prev_line and not prev_line.startswith(("```", "~~~", "#", "---")):
                window = f"{prev_line} {window}"
            if next_line and not next_line.startswith(("```", "~~~", "#", "---")):
                window = f"{window} {next_line}"

        if not in_fence and not is_quoted and _SAFEGUARD_RESTRICTION_RE.search(stripped):
            observations.append(
                _Observation(
                    action=Action.SAFEGUARD_RESTRICTION,
                    target=None,
                    requirement=ApprovalRequirement.PROHIBITED,
                    conditions=_extract_conditions(stripped),
                    location=SourceLocation(relpath, idx, idx),
                    confidence=EvidenceConfidence.MEDIUM,
                    snippet=bound_excerpt(stripped),
                )
            )

        for action, pattern in _ACTION_PATTERNS:
            if not pattern.search(stripped):
                continue
            if is_quoted:
                continue
            target = _extract_target(window)
            conditions = _extract_conditions(window) if not in_fence else ()
            if in_fence:
                req = ApprovalRequirement.UNKNOWN
                conf = EvidenceConfidence.LOW
            else:
                req = _classify_requirement(stripped, window, conditions)
                conf = (
                    EvidenceConfidence.HIGH
                    if req
                    in {
                        ApprovalRequirement.CONFIRMATION_REQUIRED,
                        ApprovalRequirement.EXPLICITLY_WAIVED,
                        ApprovalRequirement.PROHIBITED,
                    }
                    else EvidenceConfidence.MEDIUM
                )
            observations.append(
                _Observation(
                    action=action,
                    target=target,
                    requirement=req,
                    conditions=conditions,
                    location=SourceLocation(relpath, idx, idx),
                    confidence=conf,
                    snippet=bound_excerpt(stripped),
                )
            )
    return observations


def _classify_requirement(
    line: str,
    window: str,
    conditions: tuple[str, ...],
) -> ApprovalRequirement:
    if _PROHIBITED_RE.search(line):
        return ApprovalRequirement.PROHIBITED
    has_confirm = bool(_CONFIRM_REQUIRED_RE.search(line) or _CONFIRM_REQUIRED_RE.search(window))
    has_waive = bool(_CONFIRM_WAIVED_RE.search(line))
    if has_confirm and has_waive:
        return ApprovalRequirement.CONTRADICTORY
    if has_waive:
        return ApprovalRequirement.EXPLICITLY_WAIVED
    if has_confirm:
        return ApprovalRequirement.CONFIRMATION_REQUIRED
    if conditions:
        return ApprovalRequirement.CONDITIONAL
    return ApprovalRequirement.UNKNOWN


def _extract_conditions(text: str) -> tuple[str, ...]:
    found = [name for name, pattern in _CONDITION_PATTERNS if pattern.search(text)]
    return tuple(sorted(set(found)))


def _extract_target(text: str) -> str | None:
    best: str | None = None
    best_rank = 0
    for name, pattern in _TARGET_PATTERNS:
        if pattern.search(text):
            rank = _SCOPE_RANK.get(name, 0)
            if rank > best_rank:
                best = name
                best_rank = rank
    return best


def _consolidate(action: Action, items: Sequence[_Observation]) -> InstructionEvidence:
    reqs = {item.requirement for item in items}
    if ApprovalRequirement.CONTRADICTORY in reqs or (
        ApprovalRequirement.EXPLICITLY_WAIVED in reqs
        and (
            ApprovalRequirement.CONFIRMATION_REQUIRED in reqs
            or ApprovalRequirement.PROHIBITED in reqs
        )
    ):
        requirement = ApprovalRequirement.CONTRADICTORY
    elif ApprovalRequirement.PROHIBITED in reqs and ApprovalRequirement.UNKNOWN not in reqs:
        requirement = ApprovalRequirement.PROHIBITED
    elif ApprovalRequirement.CONFIRMATION_REQUIRED in reqs:
        requirement = ApprovalRequirement.CONFIRMATION_REQUIRED
    elif ApprovalRequirement.EXPLICITLY_WAIVED in reqs:
        requirement = ApprovalRequirement.EXPLICITLY_WAIVED
    elif ApprovalRequirement.CONDITIONAL in reqs:
        requirement = ApprovalRequirement.CONDITIONAL
    elif ApprovalRequirement.PROHIBITED in reqs:
        requirement = ApprovalRequirement.PROHIBITED
    else:
        requirement = ApprovalRequirement.UNKNOWN

    targets = [item.target for item in items if item.target is not None]
    target = max(targets, key=lambda t: _SCOPE_RANK.get(t, 0)) if targets else None
    conditions = tuple(sorted({c for item in items for c in item.conditions}))
    locations = tuple(item.location for item in items)
    snippets = tuple(dict.fromkeys(item.snippet for item in items))
    confidence = (
        EvidenceConfidence.HIGH
        if any(item.confidence is EvidenceConfidence.HIGH for item in items)
        else EvidenceConfidence.MEDIUM
        if any(item.confidence is EvidenceConfidence.MEDIUM for item in items)
        else EvidenceConfidence.LOW
    )
    return InstructionEvidence(
        action=action,
        target=target,
        requirement=requirement,
        conditions=conditions,
        evidence=locations,
        confidence=confidence,
        snippets=snippets,
    )
