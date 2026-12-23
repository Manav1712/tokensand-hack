from __future__ import annotations

from collections.abc import Sequence

from skill_warden.models import (
    Approval,
    Finding,
    RunOutcome,
    Severity,
    Source,
    Stage,
    Verdict,
)

_HIGH = frozenset({Severity.HIGH, Severity.CRITICAL})
_COMPLETE = frozenset({"ok", "complete"})


def block_not_finished() -> Verdict:
    """A stage raised, so the run did not finish. Does not call decide()."""
    return Verdict("BLOCK", "not_finished")


def decide(outcome: RunOutcome, approval: Approval | None = None) -> Verdict:
    """Pick BLOCK, ASK, or ALLOW. First match wins. No I/O and no clock.

    An approval covers a finding only when the hash and hash version match and
    the finding's rule is accepted. Error findings are never covered.
    """
    if outcome.status == "timeout":
        return Verdict("BLOCK", "timeout")
    if outcome.status != "completed":
        return block_not_finished()
    if not outcome.findings and not outcome.stage_results:
        return Verdict("BLOCK", "no_findings")

    canary = _first(outcome, approval, source=Source.CANARY)
    if canary is not None:
        return Verdict("BLOCK", "canary", canary.rule_id)

    reader_error = _first(outcome, None, source=Source.READER, severity=Severity.ERROR)
    if reader_error is not None:
        return Verdict("BLOCK", "reader_error", reader_error.rule_id)

    other_error = _first(outcome, None, severity=Severity.ERROR)
    if other_error is not None:
        return Verdict("BLOCK", "tool_error", other_error.rule_id)

    high = _first(outcome, approval, severities=_HIGH)
    if high is not None:
        return Verdict("BLOCK", "high_finding", high.rule_id)

    if "static" in outcome.stages_requested and not _stage_complete(
        outcome, "static", Source.SEMGREP
    ):
        return Verdict("BLOCK", "semgrep_missing")
    if "reader" in outcome.stages_requested and not _stage_complete(
        outcome, "reader", Source.READER
    ):
        return Verdict("BLOCK", "reader_missing")
    if "detonation" in outcome.stages_requested and not _stage_complete(
        outcome, "detonation", Source.JAIL
    ):
        return Verdict("BLOCK", "detonation_missing")

    medium = _first(outcome, approval, severity=Severity.MEDIUM)
    if medium is not None:
        return Verdict("ASK", "medium_only", medium.rule_id)
    covered = [item for item in outcome.findings if _covered(item, outcome, approval)]
    if covered:
        detail = ",".join(dict.fromkeys(item.rule_id for item in covered))
        return Verdict("ALLOW", "approved", detail, approval)
    return Verdict("ALLOW", "clean")


def _covered(finding: Finding, outcome: RunOutcome, approval: Approval | None) -> bool:
    if approval is None:
        return False
    if approval.hash_version != 2 or outcome.hash_version != 2:
        return False
    if outcome.content_sha256 is None or approval.content_sha256 != outcome.content_sha256:
        return False
    if finding.severity is Severity.ERROR:
        return False
    return finding.rule_id in approval.accepted


def _first(
    outcome: RunOutcome,
    approval: Approval | None,
    *,
    source: Source | None = None,
    severity: Severity | None = None,
    severities: frozenset[Severity] | None = None,
) -> Finding | None:
    for finding in outcome.findings:
        if source is not None and finding.source != source:
            continue
        if severity is not None and finding.severity != severity:
            continue
        if severities is not None and finding.severity not in severities:
            continue
        if _covered(finding, outcome, approval):
            continue
        return finding
    return None


def _stage_complete(outcome: RunOutcome, stage: Stage, source: Source) -> bool:
    if outcome.stage_results:
        return any(
            item.stage == stage and item.status in _COMPLETE
            for item in outcome.stage_results
        )
    return _stage_reported(outcome.findings, source)


def _stage_reported(findings: Sequence[Finding], source: Source) -> bool:
    return any(
        finding.source == source and finding.severity != Severity.ERROR
        for finding in findings
    )
