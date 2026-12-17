"""Fail closed unless the host runtime is new enough."""

from __future__ import annotations

import re
import shutil
import subprocess
from collections.abc import Callable
from typing import Protocol

_RUNC = re.compile(r"(\d+)\.(\d+)\.(\d+)")


def runc_satisfies(text: str) -> bool:
    """1.2.x needs >= 1.2.8, 1.3.x needs >= 1.3.3, and newer 1.x is accepted."""
    match = _RUNC.search(text)
    if match is None:
        return False
    major, minor, patch = (int(match.group(1)), int(match.group(2)), int(match.group(3)))
    if major != 1:
        return major > 1
    if minor < 2:
        return False
    if minor == 2:
        return patch >= 8
    if minor == 3:
        return patch >= 3
    return True


class _Completed(Protocol):
    returncode: int
    stdout: str


def check_host(runner: Callable[..., _Completed] | None = None) -> str:
    """Return "ok", "runsc", or a failure reason. No secret values are included."""
    run = subprocess.run if runner is None else runner
    info = run(["docker", "info"], check=False, capture_output=True, text=True)
    if getattr(info, "returncode", 1) != 0:
        return "docker_unavailable"
    runtime = str(getattr(info, "stdout", ""))
    if "runsc" in runtime and "runc" not in runtime:
        return "runsc"
    binary = shutil.which("runc")
    if binary is None:
        return "runc_missing"
    version = run([binary, "--version"], check=False, capture_output=True, text=True)
    if runc_satisfies(str(getattr(version, "stdout", ""))):
        return "ok"
    return "runc_too_old"
