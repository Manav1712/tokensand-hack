"""Detonation stage stub. Docker-based execution is deferred and fails closed."""

from __future__ import annotations

from pathlib import Path

from skill_warden.models import Finding, Severity, Source, StageResult

JAIL_TAG = "skill-warden-jail:local"
_REASON = "Docker detonation is deferred and unavailable in this release"


def detonate_skill(skill: Path) -> StageResult:
    """Refuse detonation explicitly. Never report a placeholder command as ok."""
    del skill
    return StageResult(
        "detonation",
        "unsupported",
        (Finding(Source.JAIL, "detonation_unavailable", Severity.ERROR, excerpt=_REASON),),
        detail="detonation_unavailable",
        requested=True,
        errors=("detonation_unavailable",),
    )
