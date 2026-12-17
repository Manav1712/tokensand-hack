"""Anthropic adapter. The SDK is an optional extra and is imported on use."""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol, cast

from skill_warden.llm.openai_compat import ReaderRequest
from skill_warden.llm.parse import ReaderError

_FALLBACK_BETA = "server-side-fallback-2026-07-01"
_FALLBACK_MODELS = ("claude-opus-5-5", "claude-sonnet-5-5", "claude-fable-5")


class _Messages(Protocol):
    def create(self, **kwargs: object) -> object: ...


class _BetaMessages(Protocol):
    def create(self, **kwargs: object) -> object: ...


class _Beta(Protocol):
    messages: _BetaMessages


class _Client(Protocol):
    messages: _Messages
    beta: _Beta


Factory = Callable[..., _Client]


class AnthropicClient:
    def __init__(
        self,
        *,
        model: str,
        api_key: str,
        factory: Factory | None = None,
        refusal_fallback: bool | None = None,
        effort: str | None = None,
        label: str | None = None,
    ) -> None:
        self._model = model
        self._api_key = api_key
        self._factory = _default_factory if factory is None else factory
        self._fallback = _fallback_default(model) if refusal_fallback is None else refusal_fallback
        self._effort = effort
        self.label = label or f"anthropic:{model}"
        self.primary_refused = False
        self.answered_by = model

    def complete(self, request: ReaderRequest) -> str:
        try:
            client = self._factory(api_key=self._api_key)
        except ReaderError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise ReaderError("unavailable", type(exc).__name__) from None
        output: dict[str, object] = {"format": {"type": "json_schema", "schema": request.schema}}
        if self._effort is not None:
            output["effort"] = self._effort
        kwargs: dict[str, object] = {
            "model": self._model,
            "max_tokens": max(request.max_output_tokens, 4096),
            "system": request.system,
            "messages": [{"role": "user", "content": request.user}],
            "output_config": output,
        }
        try:
            if self._fallback:
                response = client.beta.messages.create(
                    **kwargs,
                    betas=[_FALLBACK_BETA],
                    fallbacks="default",
                )
            else:
                response = client.messages.create(**kwargs)
        except ReaderError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise ReaderError("unavailable", type(exc).__name__) from None
        return _text(self, response)


def _fallback_default(model: str) -> bool:
    return any(model.startswith(name) for name in _FALLBACK_MODELS)


def _default_factory(*, api_key: str) -> _Client:
    try:
        import anthropic  # type: ignore[import-not-found]
    except ImportError:
        raise ReaderError("unavailable", "anthropic extra") from None
    return cast(_Client, anthropic.Anthropic(api_key=api_key))


def _text(client: AnthropicClient, response: object) -> str:
    stop = getattr(response, "stop_reason", None)
    model = getattr(response, "model", None)
    if isinstance(model, str) and model:
        client.answered_by = model
    if _used_fallback(response):
        client.primary_refused = True
    if stop == "refusal":
        client.primary_refused = True
        raise ReaderError("refused", "refusal")
    if stop == "max_tokens":
        raise ReaderError("invalid", "length")
    content = getattr(response, "content", None)
    if not isinstance(content, list):
        raise ReaderError("invalid", "content")
    for block in content:
        if getattr(block, "type", None) == "text":
            text = getattr(block, "text", None)
            if isinstance(text, str):
                return text
    raise ReaderError("invalid", "content")


def _used_fallback(response: object) -> bool:
    content = getattr(response, "content", None)
    if isinstance(content, list):
        for block in content:
            if getattr(block, "type", None) == "fallback":
                return True
    usage = getattr(response, "usage", None)
    iterations = getattr(usage, "iterations", None)
    if isinstance(iterations, list):
        for item in iterations:
            if getattr(item, "type", None) == "fallback_message":
                return True
    return False
