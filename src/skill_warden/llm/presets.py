"""Request-shape presets. The model name is always the user's."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Preset:
    provider: str
    base_url: str | None
    api_key_env: str | None
    token_param: str
    json_mode: str
    requires_base_url: bool
    requires_key: bool


_PRESETS = {
    "openai": Preset(
        "openai",
        "https://api.openai.com/v1",
        "OPENAI_API_KEY",
        "max_completion_tokens",
        "json_schema",
        False,
        True,
    ),
    "ollama": Preset(
        "ollama",
        "http://localhost:11434/v1",
        None,
        "max_tokens",
        "json_object",
        False,
        False,
    ),
    "openai-compatible": Preset(
        "openai-compatible",
        None,
        None,
        "max_tokens",
        "json_object",
        True,
        False,
    ),
    "anthropic": Preset(
        "anthropic",
        None,
        "ANTHROPIC_API_KEY",
        "max_tokens",
        "json_schema",
        False,
        True,
    ),
}


def preset(provider: str) -> Preset:
    found = _PRESETS.get(provider)
    if found is None:
        raise KeyError(provider)
    return found


def known(provider: str) -> bool:
    return provider in _PRESETS
