from types import SimpleNamespace

from skill_warden.llm.anthropic import AnthropicClient
from skill_warden.llm.openai_compat import ReaderRequest
from skill_warden.llm.parse import ReaderError

_REQUEST = ReaderRequest("system", "user", {"type": "object"}, 32)


class _FakeMessages:
    def __init__(self, response: object, seen: dict[str, object], beta: bool) -> None:
        self._response = response
        self._seen = seen
        self._beta = beta

    def create(self, **kwargs: object) -> object:
        self._seen["beta" if self._beta else "stable"] = kwargs
        if self._beta:
            self._seen["betas"] = kwargs.get("betas")
            self._seen["fallbacks"] = kwargs.get("fallbacks")
        return self._response


def _factory(response: object, seen: dict[str, object]):
    def factory(*, api_key: str) -> object:
        seen["api_key"] = api_key
        client = SimpleNamespace()
        client.messages = _FakeMessages(response, seen, False)
        client.beta = SimpleNamespace(messages=_FakeMessages(response, seen, True))
        return client

    return factory


def _response(text: str = '{"flags":[],"evidence":[]}', **extra: object) -> object:
    block = SimpleNamespace(type="text", text=text)
    return SimpleNamespace(
        stop_reason="end_turn",
        model="claude-opus-5-5",
        content=[block],
        **extra,
    )


def test_call_omits_temperature_and_thinking() -> None:
    seen: dict[str, object] = {}
    client = AnthropicClient(
        model="claude-opus-5-5",
        api_key="secret",
        factory=_factory(_response(), seen),  # type: ignore[arg-type]
    )

    assert client.complete(_REQUEST).startswith("{")
    body = seen["beta"]
    assert isinstance(body, dict)
    assert "temperature" not in body
    assert "thinking" not in body
    assert body["max_tokens"] >= 4096
    assert seen["fallbacks"] == "default"
    assert seen["api_key"] == "secret"


def test_text_block_is_not_the_first_block_when_a_fallback_precedes_it() -> None:
    seen: dict[str, object] = {}
    response = SimpleNamespace(
        stop_reason="end_turn",
        model="claude-sonnet-5-5",
        content=[
            SimpleNamespace(type="fallback"),
            SimpleNamespace(type="text", text='{"flags":[],"evidence":[]}'),
        ],
        usage=SimpleNamespace(iterations=[SimpleNamespace(type="fallback_message")]),
    )
    client = AnthropicClient(
        model="claude-haiku-5-5",
        api_key="secret",
        refusal_fallback=True,
        factory=_factory(response, seen),  # type: ignore[arg-type]
    )

    assert "flags" in client.complete(_REQUEST)
    assert client.primary_refused is True
    assert client.answered_by == "claude-sonnet-5-5"


def test_refusal_and_max_tokens() -> None:
    seen: dict[str, object] = {}
    refused = SimpleNamespace(stop_reason="refusal", model="m", content=[], usage=None)
    client = AnthropicClient(
        model="custom",
        api_key="secret",
        refusal_fallback=False,
        factory=_factory(refused, seen),  # type: ignore[arg-type]
    )
    try:
        client.complete(_REQUEST)
    except ReaderError as exc:
        assert exc.kind == "refused"
    else:
        raise AssertionError("refusal")
    assert "stable" in seen
    assert "beta" not in seen

    limited = SimpleNamespace(stop_reason="max_tokens", model="m", content=[], usage=None)
    client = AnthropicClient(
        model="custom",
        api_key="secret",
        refusal_fallback=False,
        factory=_factory(limited, {}),  # type: ignore[arg-type]
    )
    try:
        client.complete(_REQUEST)
    except ReaderError as exc:
        assert exc.kind == "invalid"
    else:
        raise AssertionError("length")
