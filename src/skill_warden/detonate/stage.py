"""Run one skill inside the jail. Failure before the skill runs is not a pass."""

from __future__ import annotations

import subprocess
from importlib.resources import as_file, files
from pathlib import Path

from skill_warden.detonate.isolation import check_host
from skill_warden.jail import plan
from skill_warden.models import Finding, Severity, Source, StageResult
from skill_warden.sink import session

JAIL_TAG = "skill-warden-jail:local"


def detonate_skill(skill: Path) -> StageResult:
    status = check_host()
    if status not in {"ok", "runsc"}:
        rule = "isolation_failed" if status == "runc_too_old" else "detonation_unavailable"
        return _failed(rule)
    if not _image_ready():
        return _failed("detonation_unavailable")
    try:
        with session() as current:
            argv = plan(skill, JAIL_TAG, current.sink_ip, current.network_name)
            argv.append("true")
            completed = subprocess.run(argv, check=False, timeout=90)
    except (OSError, subprocess.TimeoutExpired):
        return _failed("detonation_failed")
    if completed.returncode != 0:
        return _failed("detonation_failed")
    return StageResult(
        "detonation",
        "ok",
        (Finding(Source.JAIL, "jail.ok", Severity.INFO),),
    )


def _image_ready() -> bool:
    inspect = subprocess.run(
        ["docker", "image", "inspect", JAIL_TAG],
        check=False,
        capture_output=True,
        text=True,
    )
    if inspect.returncode == 0:
        return True
    resource = files("skill_warden").joinpath("docker", "jail")
    with as_file(resource) as context:
        build = subprocess.run(
            ["docker", "build", "-t", JAIL_TAG, str(context)],
            check=False,
            capture_output=True,
            text=True,
        )
    return build.returncode == 0


def _failed(rule: str) -> StageResult:
    return StageResult(
        "detonation",
        "failed",
        (Finding(Source.JAIL, rule, Severity.ERROR),),
    )
