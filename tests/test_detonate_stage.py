from pathlib import Path
from uuid import uuid4

from skill_warden.detonate.stage import detonate_skill
from skill_warden.models import Approval, RunOutcome, Severity, Source
from skill_warden.policy import decide


def test_detonation_is_unsupported_and_never_ok(tmp_path: Path) -> None:
    result = detonate_skill(tmp_path)

    assert result.stage == "detonation"
    assert result.status == "unsupported"
    assert result.requested is True
    assert result.detail == "detonation_unavailable"
    assert result.errors == ("detonation_unavailable",)
    assert len(result.findings) == 1
    assert result.findings[0].source is Source.JAIL
    assert result.findings[0].rule_id == "detonation_unavailable"
    assert result.findings[0].severity is Severity.ERROR


def test_approval_cannot_override_unsupported_detonation(tmp_path: Path) -> None:
    result = detonate_skill(tmp_path)
    outcome = RunOutcome(
        uuid4(),
        "completed",
        frozenset({"static", "detonation"}),
        result.findings,
        "a" * 64,
        2,
        stage_results=(result,),
    )
    approval = Approval(
        "ap-det",
        "a" * 64,
        2,
        frozenset({"detonation_unavailable"}),
        "attempted override",
        "2026-12-23",
        uuid4(),
    )

    verdict = decide(outcome, approval)

    assert verdict.decision == "BLOCK"
    assert verdict.reason == "tool_error"
    assert verdict.detail == "detonation_unavailable"
    assert verdict.approval is None
