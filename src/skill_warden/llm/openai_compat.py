"""OpenAI-compatible chat client. It never sends tools."""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass

import httpx

from skill_warden.llm.parse import ReaderError

_RETRY = frozenset({408, 409, 429})


@dataclass(frozen=True)
class ReaderRequest:
    system: str
    user: str
    schema: dict[str, object]
    max_output_tokens: int


class OpenAICompatClient:
    def __init__(
        self,
        *,
        base_url: str,
        model: str,
        api_key: str | None,
        token_param: str,
        json_mode: str,
        temperature: float | None = None,
        timeout: float = 120,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] | None = None,
        label: str | None = None,
    ) -> None:
        self._model = model
        self._api_key = api_key or ""
        self._token_param = token_param
        self._json_mode = json_mode
        self._temperature = temperature
        self._sleep = time.sleep if sleep is None else sleep
        self.label = label or f"openai-compatible:{model}"
        self.primary_refused = False
        self.answered_by = model
        headers = {}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"
        self._client = httpx.Client(
            base_url=base_url.rstrip("/") + "/",
            headers=headers,
            timeout=timeout,
            transport=transport,
        )

    def complete(self, request: ReaderRequest) -> str:
        body = self._body(request)
        last = "connection"
        for attempt in range(3):
            try:
                response = self._client.post("chat/completions", json=body)
            except httpx.HTTPError:
                last = "connection"
                if attempt == 2:
                    raise ReaderError("unavailable", last) from None
                self._sleep(0)
                continue
            if response.status_code in _RETRY or response.status_code >= 500:
                last = str(response.status_code)
                if attempt == 2:
                    raise ReaderError("unavailable", last)
                self._sleep(_retry_after(response.headers))
                continue
            if response.status_code in {401, 403, 404} or response.status_code >= 400:
                raise ReaderError("unavailable", str(response.status_code))
            return self._content(response)
        raise ReaderError("unavailable", last)

    def _body(self, request: ReaderRequest) -> dict[str, object]:
        body: dict[str, object] = {
            "model": self._model,
            "messages": [
                {"role": "system", "content": request.system},
                {"role": "user", "content": request.user},
            ],
            self._token_param: request.max_output_tokens,
        }
        if self._temperature is not None:
            body["temperature"] = self._temperature
        if self._json_mode == "json_schema":
            body["response_format"] = {
                "type": "json_schema",
                "json_schema": {
                    "name": "skill_warden_reader",
                    "schema": request.schema,
                    "strict": True,
                },
            }
        elif self._json_mode == "json_object":
            body["response_format"] = {"type": "json_object"}
        return body

    def _content(self, response: httpx.Response) -> str:
        try:
            payload = response.json()
        except ValueError:
            raise ReaderError("unavailable", "body") from None
        try:
            choice = payload["choices"][0]
            message = choice["message"]
        except (KeyError, IndexError, TypeError):
            raise ReaderError("unavailable", "body") from None
        refusal = message.get("refusal") if isinstance(message, dict) else None
        if isinstance(refusal, str) and refusal:
            self.primary_refused = True
            raise ReaderError("refused", "refusal")
        finish = choice.get("finish_reason") if isinstance(choice, dict) else None
        if finish == "length":
            raise ReaderError("invalid", "length")
        content = message.get("content") if isinstance(message, dict) else None
        if not isinstance(content, str):
            raise ReaderError("invalid", "content")
        return content


def _retry_after(headers: Mapping[str, str]) -> float:
    raw = headers.get("retry-after") or headers.get("Retry-After")
    if raw is None:
        return 0
    try:
        return max(0.0, float(raw))
    except ValueError:
        return 0
