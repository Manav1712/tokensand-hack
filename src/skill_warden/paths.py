from __future__ import annotations

import os
import sys
from pathlib import Path


def config_file() -> Path:
    """The user config file. A project file is never chosen here."""
    configured = os.environ.get("SKILL_WARDEN_CONFIG")
    if configured:
        return Path(configured)
    xdg = os.environ.get("XDG_CONFIG_HOME")
    if xdg:
        return Path(xdg) / "skill-warden" / "config.toml"
    if sys.platform == "win32":
        roaming = os.environ.get("APPDATA")
        if roaming:
            return Path(roaming) / "skill-warden" / "config.toml"
        return Path.home() / "AppData" / "Roaming" / "skill-warden" / "config.toml"
    return Path.home() / ".config" / "skill-warden" / "config.toml"


def config_dir() -> Path:
    return config_file().parent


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
