"""Developer-facing terminal, Markdown, and machine-readable JSON review reports."""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from typing import Literal

from skill_warden import __version__
from skill_warden.git_review import ReviewSummary, SkillReviewItem
from skill_warden.models import Severity
from skill_warden.redact import redact
from skill_warden.static.rules import rules_sha256

_ANSI_RE = re.compile(r"\x1b\[[0-9;]*[a-zA-Z]")
_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_WORKFLOW_CMD_RE = re.compile(r"(?m)^(\s*)::")


def sanitize_terminal(text: str, secrets: Sequence[str] = ()) -> str:
    """Strip ANSI/control characters and GitHub workflow commands; redact secrets."""
    cleaned = redact(text, list(secrets))
    cleaned = _ANSI_RE.sub("", cleaned)
    cleaned = _CONTROL_RE.sub("", cleaned)
    return _WORKFLOW_CMD_RE.sub(r"\1\\:\\:", cleaned)


def sanitize_markdown(text: str, secrets: Sequence[str] = ()) -> str:
    """Escape untrusted text for safe Markdown rendering."""
    cleaned = sanitize_terminal(text, secrets)
    for ch in ("\\", "<", ">", "[", "]", "`"):
        cleaned = cleaned.replace(ch, f"\\{ch}")
    return cleaned


def item_needs_review(item: SkillReviewItem) -> bool:
    """Return True when a skill change has material security-relevant observations."""
    if item.status == "added":
        return True
    if any(
        c.direction in {"safeguard_weakened", "review_required"}
        for c in item.instruction_changes
    ):
        return True
    comp = item.comparison
    if comp is None:
        return False
    if not comp.analysis_complete or not comp.profile_compatible:
        return True
    if any(
        f.severity in {Severity.MEDIUM, Severity.HIGH, Severity.CRITICAL, Severity.ERROR}
        for f in comp.new_findings
    ):
        return True
    if any(
        c.kind.value
        in {
            "network_destination",
            "credential_reference",
            "publication",
            "deletion",
            "persistent_instruction",
            "bundled_executable",
        }
        for c in comp.new_capabilities
    ):
        return True
    return any(
        rc.kind
        in {
            "referenced_helper_changed",
            "new_helper_referenced",
            "unreferenced_file_became_relevant",
        }
        for rc in comp.reference_changes
    )


def review_exit_code(
    summary: ReviewSummary,
    *,
    fail_on: Literal["none", "incomplete", "review_required"] = "incomplete",
) -> int:
    """Separate advisory review exit codes from enforcement and incomplete-analysis exits."""
    if fail_on == "none":
        return 0
    if not summary.analysis_complete:
        return 20
    if fail_on == "review_required" and (
        any(item_needs_review(item) for item in summary.items) or bool(summary.unsupported_changes)
    ):
        return 10
    return 0


def render_review_text(summary: ReviewSummary, *, secrets: Sequence[str] = ()) -> str:
    """Render a concise terminal report following the target information hierarchy."""
    lines: list[str] = ["Skill update review"]
    base_disp = (summary.base_commit[:12] if summary.base_commit else summary.base_ref)
    head_disp = (summary.head_commit[:12] if summary.head_commit else summary.head_ref)
    lines.append(f"Base       {sanitize_terminal(base_disp, secrets)}")
    lines.append(f"Head       {sanitize_terminal(head_disp, secrets)}")

    counts = _counts(summary)
    lines.append(f"{len(summary.items)} skills compared")
    if counts["added"]:
        lines.append(f"{counts['added']} added")
    if counts["removed"]:
        lines.append(f"{counts['removed']} removed")
    lines.append(f"{counts['changed']} changed")
    lines.append(f"{counts['unchanged']} unchanged")

    review_req = [item for item in summary.items if item_needs_review(item)]
    safeguards = [
        item
        for item in summary.items
        if item not in review_req
        and any(c.direction == "safeguard_added" for c in item.instruction_changes)
    ]
    other = [
        item
        for item in summary.items
        if item not in review_req and item not in safeguards and item.status != "unchanged"
    ]

    if review_req or summary.unsupported_changes:
        lines.append("")
        lines.append("REVIEW REQUIRED")
        for item in review_req:
            lines.append(sanitize_terminal(item.skill_id, secrets))
            for reason, ev in _item_highlights(item, secrets):
                lines.append(f"  {reason}")
                if ev:
                    lines.append(f"  Evidence: {ev}")
        for note in summary.unsupported_changes:
            lines.append(f"  Unsupported change: {sanitize_terminal(note, secrets)}")

    if safeguards:
        lines.append("")
        lines.append("SAFEGUARD ADDED")
        for item in safeguards:
            lines.append(sanitize_terminal(item.skill_id, secrets))
            for change in item.instruction_changes:
                if change.direction == "safeguard_added":
                    lines.append(f"  {sanitize_terminal(change.summary, secrets)}")
                    if change.after_evidence:
                        lines.append(f"  Evidence: {change.after_evidence[0].format()}")

    if other:
        lines.append("")
        lines.append("OTHER CHANGES")
        for item in other:
            lines.append(sanitize_terminal(item.skill_id, secrets))
            if item.status == "removed":
                lines.append("  Skill removed")
            elif item.comparison is not None:
                changed_files = [
                    d.relpath for d in item.comparison.file_diffs if d.status != "unchanged"
                ]
                lines.append(
                    f"  Modified files: {sanitize_terminal(', '.join(changed_files[:5]), secrets)}"
                )

    unresolved = _existing_unresolved(summary)
    if unresolved:
        lines.append("")
        lines.append("EXISTING UNRESOLVED FINDINGS")
        for skill_id, rule_id, loc in unresolved:
            lines.append(
                f"  {sanitize_terminal(skill_id, secrets)}: "
                f"{sanitize_terminal(rule_id, secrets)} ({sanitize_terminal(loc, secrets)})"
            )

    lines.append("")
    lines.append("Coverage")
    lines.append(
        "  Static analysis complete"
        if summary.analysis_complete
        else "  Static analysis incomplete"
    )
    lines.append(
        "  Semantic analysis enabled"
        if summary.semantic_enabled
        else "  Semantic analysis disabled"
    )
    lines.append("  Runtime behavior not evaluated")
    for note in summary.coverage_notes:
        lines.append(f"  Note: {sanitize_terminal(note, secrets)}")

    return "\n".join(lines) + "\n"


def render_review_markdown(summary: ReviewSummary, *, secrets: Sequence[str] = ()) -> str:
    """Render an escaped Markdown report suitable for GitHub Actions job summaries."""
    base_disp = summary.base_commit[:12] if summary.base_commit else summary.base_ref
    head_disp = summary.head_commit[:12] if summary.head_commit else summary.head_ref
    counts = _counts(summary)
    lines = [
        "## Skill update review",
        "",
        f"- **Mode:** `{summary.mode}`",
        f"- **Base:** `{sanitize_markdown(base_disp, secrets)}`",
        f"- **Head:** `{sanitize_markdown(head_disp, secrets)}`",
        (
            f"- **Skills:** {len(summary.items)} compared "
            f"({counts['added']} added, {counts['removed']} removed, "
            f"{counts['changed']} changed, {counts['unchanged']} unchanged)"
        ),
        "",
    ]

    review_req = [item for item in summary.items if item_needs_review(item)]
    safeguards = [
        item
        for item in summary.items
        if item not in review_req
        and any(c.direction == "safeguard_added" for c in item.instruction_changes)
    ]
    other = [
        item
        for item in summary.items
        if item not in review_req and item not in safeguards and item.status != "unchanged"
    ]

    if review_req or summary.unsupported_changes:
        lines.append("### Review Required")
        lines.append("")
        for item in review_req:
            lines.append(f"- **{sanitize_markdown(item.skill_id, secrets)}** (`{item.status}`)")
            for reason, ev in _item_highlights(item, secrets, markdown=True):
                suffix = f" — `{ev}`" if ev else ""
                lines.append(f"  - {reason}{suffix}")
        for note in summary.unsupported_changes:
            lines.append(f"- **Unsupported change:** {sanitize_markdown(note, secrets)}")
        lines.append("")

    if safeguards:
        lines.append("### Safeguard Added")
        lines.append("")
        for item in safeguards:
            lines.append(f"- **{sanitize_markdown(item.skill_id, secrets)}**")
            for change in item.instruction_changes:
                if change.direction == "safeguard_added":
                    ev = f" — `{change.after_evidence[0].format()}`" if change.after_evidence else ""
                    lines.append(f"  - {sanitize_markdown(change.summary, secrets)}{ev}")
        lines.append("")

    if other:
        lines.append("### Other Changes")
        lines.append("")
        for item in other:
            lines.append(f"- **{sanitize_markdown(item.skill_id, secrets)}** (`{item.status}`)")
        lines.append("")

    lines.append("### Coverage")
    lines.append("")
    lines.append(
        "- Static analysis: **complete**"
        if summary.analysis_complete
        else "- Static analysis: **incomplete**"
    )
    lines.append(
        "- Semantic analysis: **enabled**"
        if summary.semantic_enabled
        else "- Semantic analysis: **disabled**"
    )
    lines.append("- Runtime behavior: **not evaluated**")
    for note in summary.coverage_notes:
        lines.append(f"- Limitation: {sanitize_markdown(note, secrets)}")
    lines.append("")
    return "\n".join(lines)


def render_review_json(summary: ReviewSummary, *, secrets: Sequence[str] = ()) -> str:
    """Render the versioned machine-readable review envelope (`skill-warden/review@1`)."""
    counts = _counts(summary)
    payload: dict[str, object] = {
        "schema": "skill-warden/review@1",
        "tool": {
            "name": "skill-warden",
            "version": __version__,
            "rules_sha256": rules_sha256(),
        },
        "comparison": {
            "mode": summary.mode,
            "base_ref": summary.base_ref,
            "head_ref": summary.head_ref,
            "base_commit": summary.base_commit,
            "head_commit": summary.head_commit,
        },
        "summary": {
            "skills": len(summary.items),
            "counts": counts,
            "review_required": sum(1 for item in summary.items if item_needs_review(item)),
            "analysis_complete": summary.analysis_complete,
            "unsupported_changes": [
                sanitize_terminal(note, secrets) for note in summary.unsupported_changes
            ],
        },
        "skills": [_skill_json(item, secrets) for item in summary.items],
        "coverage": {
            "static": "complete" if summary.analysis_complete else "incomplete",
            "semantic": "enabled" if summary.semantic_enabled else "disabled",
            "runtime": "not_evaluated",
            "notes": [sanitize_terminal(note, secrets) for note in summary.coverage_notes],
        },
    }
    return json.dumps(payload, indent=2) + "\n"


def _skill_json(item: SkillReviewItem, secrets: Sequence[str]) -> dict[str, object]:
    body: dict[str, object] = {
        "skill_id": sanitize_terminal(item.skill_id, secrets),
        "status": item.status,
        "base_root": item.base_root,
        "head_root": item.head_root,
        "review_required": item_needs_review(item),
        "instruction_changes": [
            {
                "kind": c.kind.value,
                "action": c.action.value,
                "direction": c.direction,
                "summary": sanitize_terminal(c.summary, secrets),
                "before_requirement": c.before_requirement.value if c.before_requirement else None,
                "after_requirement": c.after_requirement.value if c.after_requirement else None,
                "before_evidence": [loc.format() for loc in c.before_evidence],
                "after_evidence": [loc.format() for loc in c.after_evidence],
                "confidence": c.confidence.value,
            }
            for c in item.instruction_changes
        ],
    }
    if item.comparison is not None:
        comp = item.comparison
        body["hashes"] = {"before": comp.before_hash, "after": comp.after_hash}
        body["files"] = [
            {"path": d.relpath, "status": d.status}
            for d in comp.file_diffs
            if d.status != "unchanged"
        ]
        body["new_capabilities"] = [
            {
                "kind": c.kind.value,
                "value": sanitize_terminal(c.value, secrets),
                "basis": c.basis.value,
                "location": c.location.format(),
            }
            for c in comp.new_capabilities
        ]
        body["removed_capabilities"] = [
            {
                "kind": c.kind.value,
                "value": sanitize_terminal(c.value, secrets),
                "basis": c.basis.value,
                "location": c.location.format(),
            }
            for c in comp.removed_capabilities
        ]
        body["new_findings"] = [f.to_row() for f in comp.new_findings]
        body["findings_no_longer_detected"] = [
            f.to_row() for f in comp.findings_no_longer_detected
        ]
        body["existing_findings"] = [f.to_row() for f in comp.existing_findings]
        body["reference_changes"] = [
            {
                "kind": rc.kind,
                "source": rc.source_location.format(),
                "target": rc.target_path,
                "detail": sanitize_terminal(rc.detail, secrets),
            }
            for rc in comp.reference_changes
        ]
        body["analysis_complete"] = comp.analysis_complete
        body["profile_compatible"] = comp.profile_compatible
    return body


def _counts(summary: ReviewSummary) -> dict[str, int]:
    counts = {"added": 0, "removed": 0, "changed": 0, "unchanged": 0}
    for item in summary.items:
        if item.status == "added":
            counts["added"] += 1
        elif item.status == "removed":
            counts["removed"] += 1
        elif item.status == "unchanged":
            counts["unchanged"] += 1
        else:
            counts["changed"] += 1
    return counts


def _item_highlights(
    item: SkillReviewItem,
    secrets: Sequence[str],
    *,
    markdown: bool = False,
) -> list[tuple[str, str]]:
    esc = sanitize_markdown if markdown else sanitize_terminal
    highlights: list[tuple[str, str]] = []
    if item.status == "added":
        highlights.append(("New skill added", item.head_root or ""))
    for change in item.instruction_changes:
        if change.direction in {"safeguard_weakened", "review_required"}:
            ev = change.after_evidence[0].format() if change.after_evidence else ""
            highlights.append((esc(change.summary, secrets), ev))
    comp = item.comparison
    if comp is not None:
        if not comp.analysis_complete:
            highlights.append(("Analysis incomplete", ""))
        for finding in comp.new_findings:
            if finding.severity in {Severity.MEDIUM, Severity.HIGH, Severity.CRITICAL, Severity.ERROR}:
                loc = f"{finding.file}:{finding.line}" if finding.line else finding.file
                highlights.append(
                    (f"New {finding.severity.value} finding: {esc(finding.rule_id, secrets)}", loc)
                )
        for cap in comp.new_capabilities:
            if cap.kind.value == "network_destination":
                highlights.append(
                    (f"New external destination: {esc(cap.value, secrets)}", cap.location.format())
                )
            elif cap.kind.value == "bundled_executable":
                highlights.append(
                    (f"New bundled executable: {esc(cap.value, secrets)}", cap.location.format())
                )
            elif cap.kind.value in {"credential_reference", "persistent_instruction"}:
                highlights.append(
                    (
                        f"New {cap.kind.value.replace('_', ' ')}: {esc(cap.value, secrets)}",
                        cap.location.format(),
                    )
                )
        for rc in comp.reference_changes:
            if rc.kind in {
                "referenced_helper_changed",
                "new_helper_referenced",
                "unreferenced_file_became_relevant",
            }:
                highlights.append((esc(rc.detail, secrets), rc.source_location.format()))
    return highlights


def _existing_unresolved(summary: ReviewSummary) -> list[tuple[str, str, str]]:
    found: list[tuple[str, str, str]] = []
    for item in summary.items:
        comp = item.comparison
        if comp is None:
            continue
        for f in comp.existing_findings:
            if f.severity in {Severity.MEDIUM, Severity.HIGH, Severity.CRITICAL, Severity.ERROR}:
                loc = f"{f.file}:{f.line}" if f.line else f.file
                found.append((item.skill_id, f.rule_id, loc))
    return found
