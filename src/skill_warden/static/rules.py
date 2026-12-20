"""Bundled Semgrep rules shipped inside the package."""

from __future__ import annotations

import hashlib
from importlib.resources import as_file, files
from pathlib import Path


def bundled_configs() -> list[Path]:
    """Every bundled rule file. The liveness canary is included."""
    found = sorted(path for path in _root().glob("*.yaml") if path.is_file())
    if not found:
        raise FileNotFoundError("bundled rules")
    return found


def rules_sha256() -> str:
    """Content hash of the bundled rule files, in name order."""
    digest = hashlib.sha256()
    for path in bundled_configs():
        digest.update(path.name.encode())
        digest.update(b"\0")
        digest.update(path.read_bytes())
    return digest.hexdigest()


def _root() -> Path:
    resource = files("skill_warden").joinpath("rules")
    with as_file(resource) as path:
        return Path(path)
