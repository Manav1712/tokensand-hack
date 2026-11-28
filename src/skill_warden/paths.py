from __future__ import annotations

import os
import sys
import tempfile
from importlib.resources import files
from importlib.resources.abc import Traversable
from pathlib import Path


def bundled_dir(*parts: str) -> Path:
    """A directory shipped inside the skill_warden package."""
    resource = files("skill_warden").joinpath(*parts)
    if isinstance(resource, Path) and resource.is_dir():
        return resource
    dest = Path(tempfile.mkdtemp(prefix="skill-warden-"))
    _copy_tree(resource, dest)
    return dest


def _copy_tree(resource: Traversable, dest: Path) -> None:
    dest.mkdir(parents=True, exist_ok=True)
    for child in resource.iterdir():
        target = dest / child.name
        if child.is_dir():
            _copy_tree(child, target)
        else:
            target.write_bytes(child.read_bytes())


def data_dir() -> Path:
    configured = os.environ.get("SKILL_WARDEN_HOME")
    if configured:
        return Path(configured)
    xdg = os.environ.get("XDG_DATA_HOME")
    if xdg:
        return Path(xdg) / "skill-warden"
    if sys.platform == "win32":
        local = os.environ.get("LOCALAPPDATA")
        if local:
            return Path(local) / "skill-warden"
        return Path.home() / "AppData" / "Local" / "skill-warden"
    return Path.home() / ".local" / "share" / "skill-warden"
