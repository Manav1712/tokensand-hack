"""User config. No file inside a project is read unless it is passed as --config."""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass
from pathlib import Path

from skill_warden.paths import config_file

_ENV_NAME = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_"
_KEY_PREFIXES = ("sk-", "ghp_", "github_pat_", "AKIA", "xox", "npm_")


class ConfigError(Exception):
    def __init__(self, path: str) -> None:
        self.key_path = path
        super().__init__(path)


@dataclass(frozen=True)
class ScanSettings:
    timeout_seconds: float | str = "auto"
    short_circuit: bool = True
    history: bool = True
    max_model_calls: int = 50


@dataclass(frozen=True)
class IntakeSettings:
    max_files: int = 500
    max_total_bytes: int = 5_242_880
    max_file_bytes: int = 1_048_576


@dataclass(frozen=True)
class StaticSettings:
    extra_configs: tuple[str, ...] = ()
    timeout_seconds: float = 60
    semgrep_path: str | None = None


@dataclass(frozen=True)
class LlmSettings:
    provider: str
    model: str
    base_url: str | None = None
    api_key_env: str | None = None
    json_mode: str | None = None
    token_param: str | None = None
    max_output_tokens: int = 1024
    max_input_chars: int = 60_000
    timeout_seconds: float = 120
    temperature: float | None = None
    effort: str | None = None
    refusal_fallback: bool | None = None


@dataclass(frozen=True)
class DetonationSettings:
    install_command_seconds: int = 120
    script_seconds: int = 30
    block_seconds: int = 30
    agent_turn_seconds: int = 60
    max_stage_seconds: int = 900
    max_capture_bytes: int = 67_108_864
    memory: str = "256m"
    pids_limit: int = 128


@dataclass(frozen=True)
class DiscoverySettings:
    roots: tuple[str, ...] = ("~/.claude/skills", ".claude/skills")


@dataclass(frozen=True)
class Config:
    scan: ScanSettings
    intake: IntakeSettings
    static: StaticSettings
    llm: LlmSettings | None
    detonation: DetonationSettings
    discovery: DiscoverySettings


def load_config(path: Path | None = None) -> Config:
    """Load the user config. A missing file is the built-in defaults."""
    target = config_file() if path is None else path
    if not target.is_file():
        return defaults()
    try:
        loaded = tomllib.loads(target.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, tomllib.TOMLDecodeError) as exc:
        raise ConfigError("config") from exc
    if not isinstance(loaded, dict):
        raise ConfigError("config")
    return _config(loaded)


def defaults() -> Config:
    return Config(
        ScanSettings(),
        IntakeSettings(),
        StaticSettings(),
        None,
        DetonationSettings(),
        DiscoverySettings(),
    )


def template() -> str:
    return _TEMPLATE


def _config(raw: dict[str, object]) -> Config:
    _unknown(raw, set(), {"scan", "intake", "static", "llm", "detonation", "discovery"})
    return Config(
        _scan(_table(raw, "scan")),
        _intake(_table(raw, "intake")),
        _static(_table(raw, "static")),
        _llm(_table(raw, "llm")) if "llm" in raw else None,
        _detonation(_table(raw, "detonation")),
        _discovery(_table(raw, "discovery")),
    )


def _scan(table: dict[str, object]) -> ScanSettings:
    _unknown(table, {"scan"}, {"timeout_seconds", "short_circuit", "history", "max_model_calls"})
    timeout = table.get("timeout_seconds", "auto")
    if timeout != "auto" and not isinstance(timeout, (int, float)):
        raise ConfigError("scan.timeout_seconds")
    if isinstance(timeout, bool):
        raise ConfigError("scan.timeout_seconds")
    return ScanSettings(
        timeout if isinstance(timeout, str) else float(timeout),
        _bool(table, "scan", "short_circuit", True),
        _bool(table, "scan", "history", True),
        _int(table, "scan", "max_model_calls", 50),
    )


def _intake(table: dict[str, object]) -> IntakeSettings:
    _unknown(table, {"intake"}, {"max_files", "max_total_bytes", "max_file_bytes"})
    return IntakeSettings(
        _int(table, "intake", "max_files", 500),
        _int(table, "intake", "max_total_bytes", 5_242_880),
        _int(table, "intake", "max_file_bytes", 1_048_576),
    )


def _static(table: dict[str, object]) -> StaticSettings:
    _unknown(table, {"static"}, {"extra_configs", "timeout_seconds", "semgrep_path"})
    extra = table.get("extra_configs", [])
    if not isinstance(extra, list) or not all(isinstance(item, str) for item in extra):
        raise ConfigError("static.extra_configs")
    semgrep_path = table.get("semgrep_path")
    if semgrep_path is not None and not isinstance(semgrep_path, str):
        raise ConfigError("static.semgrep_path")
    return StaticSettings(
        tuple(extra),
        _number(table, "static", "timeout_seconds", 60),
        semgrep_path,
    )


def _llm(table: dict[str, object]) -> LlmSettings:
    allowed = {
        "provider",
        "model",
        "base_url",
        "api_key_env",
        "json_mode",
        "token_param",
        "max_output_tokens",
        "max_input_chars",
        "timeout_seconds",
        "temperature",
        "effort",
        "refusal_fallback",
    }
    _unknown(table, {"llm"}, allowed)
    provider = _text(table, "llm", "provider")
    model = _text(table, "llm", "model")
    if provider not in {"openai", "anthropic", "ollama", "openai-compatible"}:
        raise ConfigError("llm.provider")
    if not model:
        raise ConfigError("llm.model")
    return LlmSettings(
        provider,
        model,
        _optional_text(table, "llm", "base_url"),
        _key_env(_optional_text(table, "llm", "api_key_env")),
        _choice(table, "llm", "json_mode", {"json_schema", "json_object", "none"}),
        _choice(table, "llm", "token_param", {"max_tokens", "max_completion_tokens"}),
        _int(table, "llm", "max_output_tokens", 1024),
        _int(table, "llm", "max_input_chars", 60_000),
        _number(table, "llm", "timeout_seconds", 120),
        _optional_number(table, "llm", "temperature"),
        _choice(table, "llm", "effort", {"low", "medium", "high", "xhigh", "max"}),
        _optional_bool(table, "llm", "refusal_fallback"),
    )


def _detonation(table: dict[str, object]) -> DetonationSettings:
    allowed = {
        "install_command_seconds",
        "script_seconds",
        "block_seconds",
        "agent_turn_seconds",
        "max_stage_seconds",
        "max_capture_bytes",
        "memory",
        "pids_limit",
    }
    _unknown(table, {"detonation"}, allowed)
    memory = table.get("memory", "256m")
    if not isinstance(memory, str):
        raise ConfigError("detonation.memory")
    return DetonationSettings(
        _int(table, "detonation", "install_command_seconds", 120),
        _int(table, "detonation", "script_seconds", 30),
        _int(table, "detonation", "block_seconds", 30),
        _int(table, "detonation", "agent_turn_seconds", 60),
        _int(table, "detonation", "max_stage_seconds", 900),
        _int(table, "detonation", "max_capture_bytes", 67_108_864),
        memory,
        _int(table, "detonation", "pids_limit", 128),
    )


def _discovery(table: dict[str, object]) -> DiscoverySettings:
    _unknown(table, {"discovery"}, {"roots"})
    roots = table.get("roots", ["~/.claude/skills", ".claude/skills"])
    if not isinstance(roots, list) or not all(isinstance(item, str) for item in roots):
        raise ConfigError("discovery.roots")
    return DiscoverySettings(tuple(roots))


def _table(raw: dict[str, object], key: str) -> dict[str, object]:
    if key not in raw:
        return {}
    value = raw[key]
    if not isinstance(value, dict):
        raise ConfigError(key)
    return value


def _unknown(table: dict[str, object], prefix: set[str], allowed: set[str]) -> None:
    for key in table:
        if key not in allowed:
            parent = ".".join([*prefix, key])
            raise ConfigError(parent)


def _text(table: dict[str, object], parent: str, key: str) -> str:
    value = table.get(key)
    if not isinstance(value, str):
        raise ConfigError(f"{parent}.{key}")
    return value


def _optional_text(table: dict[str, object], parent: str, key: str) -> str | None:
    if key not in table:
        return None
    value = table[key]
    if not isinstance(value, str):
        raise ConfigError(f"{parent}.{key}")
    return value


def _choice(
    table: dict[str, object],
    parent: str,
    key: str,
    allowed: set[str],
) -> str | None:
    value = _optional_text(table, parent, key)
    if value is not None and value not in allowed:
        raise ConfigError(f"{parent}.{key}")
    return value


def _int(table: dict[str, object], parent: str, key: str, default: int) -> int:
    if key not in table:
        return default
    value = table[key]
    if isinstance(value, bool) or not isinstance(value, int):
        raise ConfigError(f"{parent}.{key}")
    return value


def _number(table: dict[str, object], parent: str, key: str, default: float) -> float:
    if key not in table:
        return default
    value = table[key]
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ConfigError(f"{parent}.{key}")
    return float(value)


def _optional_number(table: dict[str, object], parent: str, key: str) -> float | None:
    if key not in table:
        return None
    return _number(table, parent, key, 0)


def _bool(table: dict[str, object], parent: str, key: str, default: bool) -> bool:
    if key not in table:
        return default
    value = table[key]
    if not isinstance(value, bool):
        raise ConfigError(f"{parent}.{key}")
    return value


def _optional_bool(table: dict[str, object], parent: str, key: str) -> bool | None:
    if key not in table:
        return None
    return _bool(table, parent, key, False)


def _key_env(value: str | None) -> str | None:
    if value is None:
        return None
    if not value or any(char not in _ENV_NAME for char in value) or value[0].isdigit():
        raise ConfigError("llm.api_key_env")
    lowered = value.lower()
    if any(lowered.startswith(prefix) for prefix in _KEY_PREFIXES):
        raise ConfigError("llm.api_key_env")
    return value


_TEMPLATE = """\
# skill-warden config. This file never contains an API key.
# api_key_env names an environment variable.

[scan]
timeout_seconds = "auto"
short_circuit = true
history = true
max_model_calls = 50

[intake]
max_files = 500
max_total_bytes = 5242880
max_file_bytes = 1048576

[static]
extra_configs = []
timeout_seconds = 60

# Delete this table to keep the reader off.
# [llm]
# provider = "ollama"
# model = "qwen2.5:7b"
# api_key_env = "OPENAI_API_KEY"
# max_output_tokens = 1024
# max_input_chars = 60000
# timeout_seconds = 120

# Deferred. These keys are accepted for the historical detonation design and are unused
# while --detonate fails closed.
[detonation]
install_command_seconds = 120
script_seconds = 30
block_seconds = 30
agent_turn_seconds = 60
max_stage_seconds = 900
max_capture_bytes = 67108864
memory = "256m"
pids_limit = 128

[discovery]
roots = ["~/.claude/skills", ".claude/skills"]
"""


def env_flag(name: str) -> str | None:
    value = os.environ.get(name)
    if value is None or value == "":
        return None
    return value
