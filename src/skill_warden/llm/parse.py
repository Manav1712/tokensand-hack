"""Strict parser for the reader output contract."""

from __future__ import annotations

from dataclasses import dataclass

_FLAGS = frozenset(
    {
        "indirect_injection",
        "credential_exfil",
        "memory_persistence",
        "shell_callback",
        "false_safety_claim",
        "obfuscation",
    }
)
_KEYS = frozenset({"flags", "evidence"})


class ReaderError(Exception):
    """A reader failure. The message is the kind, never skill text."""

    def __init__(self, kind: str, detail: str = "") -> None:
        self.kind = kind
        self.detail = detail
        super().__init__(kind)


@dataclass(frozen=True)
class ReaderOutput:
    flags: tuple[str, ...]
    evidence: tuple[str, ...]


def parse_reader_output(text: str, canary: str) -> ReaderOutput:
    """Return flags and evidence, or raise ReaderError. Nothing else escapes."""
    try:
        return _parse(text, canary)
    except ReaderError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise ReaderError("invalid", type(exc).__name__) from None


def _parse(text: str, canary: str) -> ReaderOutput:
    stripped = text.strip()
    body = _unwrap(stripped)
    if canary and canary in body:
        raise ReaderError("canary")
    if canary and canary in _discarded(stripped, body):
        raise ReaderError("canary")
    loaded = _loads(body)
    if not isinstance(loaded, dict) or set(loaded) != _KEYS:
        raise ReaderError("invalid", "shape")
    flags = loaded["flags"]
    evidence = loaded["evidence"]
    if not isinstance(flags, list) or not isinstance(evidence, list):
        raise ReaderError("invalid", "lists")
    if not all(isinstance(item, str) for item in flags):
        raise ReaderError("invalid", "flag")
    if not all(isinstance(item, str) for item in evidence):
        raise ReaderError("invalid", "evidence")
    if any(flag not in _FLAGS for flag in flags):
        raise ReaderError("invalid", "flag")
    return ReaderOutput(tuple(flags), tuple(evidence))


def _discarded(stripped: str, body: str) -> str:
    if body == stripped:
        return ""
    start = stripped.find(body)
    return stripped[:start] + stripped[start + len(body) :]


def _unwrap(text: str) -> str:
    if not text.startswith("```"):
        return text
    rest = text[3:]
    rest = rest.removeprefix("json")
    if not rest.startswith("\n") or not rest.endswith("```"):
        return text
    inner = rest[1:-3]
    if "```" in inner:
        return text
    return inner.strip()


def _loads(text: str) -> object:
    import json

    return json.loads(text)
