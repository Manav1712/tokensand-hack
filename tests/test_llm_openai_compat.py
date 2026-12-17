import json

import httpx

from skill_warden.llm.openai_compat import OpenAICompatClient, ReaderRequest
from skill_warden.llm.parse import ReaderError
from skill_warden.llm.presets import preset

_REQUEST = ReaderRequest("system", "user", {"type": "object"}, 32)


def _client(handler, **kwargs: object) -> OpenAICompatClient:
    return OpenAICompatClient(
        base_url="http://example.invalid/v1",
        model="demo",
        api_key="secret",
        token_param="max_tokens",
        json_mode="json_object",
        transport=httpx.MockTransport(handler),
        sleep=lambda _seconds: None,
        **kwargs,  # type: ignore[arg-type]
    )


def test_openai_preset_shape() -> None:
    chosen = preset("openai")

    assert chosen.base_url == "https://api.openai.com/v1"
    assert chosen.api_key_env == "OPENAI_API_KEY"
    assert chosen.token_param == "max_completion_tokens"
    assert chosen.json_mode == "json_schema"


def test_ollama_preset_shape() -> None:
    chosen = preset("ollama")

    assert chosen.base_url == "http://localhost:11434/v1"
    assert chosen.api_key_env is None
    assert chosen.token_param == "max_tokens"
    assert chosen.json_mode == "json_object"


def test_request_has_no_tools_and_names_the_schema() -> None:
    seen: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["body"] = json.loads(request.content.decode())
        seen["auth"] = request.headers.get("authorization")
        return httpx.Response(
            200,
            json={"choices": [{"finish_reason": "stop", "message": {"content": "{}"}}]},
        )

    client = OpenAICompatClient(
        base_url="https://api.openai.com/v1",
        model="gpt",
        api_key="secret",
        token_param="max_completion_tokens",
        json_mode="json_schema",
        temperature=0,
        transport=httpx.MockTransport(handler),
        sleep=lambda _seconds: None,
    )

    assert client.complete(_REQUEST) == "{}"
    body = seen["body"]
    assert isinstance(body, dict)
    assert "tools" not in body
    assert "tool_choice" not in body
    assert body["temperature"] == 0
    assert body["max_completion_tokens"] == 32
    schema = body["response_format"]["json_schema"]
    assert schema["name"] == "skill_warden_reader"
    assert seen["auth"] == "Bearer secret"


def test_temperature_is_omitted_when_unset() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode())
        assert "temperature" not in body
        assert "authorization" not in {key.lower() for key in request.headers}
        return httpx.Response(
            200,
            json={"choices": [{"finish_reason": "stop", "message": {"content": "{}"}}]},
        )

    client = OpenAICompatClient(
        base_url="http://localhost:11434/v1",
        model="qwen",
        api_key=None,
        token_param="max_tokens",
        json_mode="json_object",
        transport=httpx.MockTransport(handler),
        sleep=lambda _seconds: None,
    )

    assert client.complete(_REQUEST) == "{}"


def test_length_and_refusal() -> None:
    def length(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"choices": [{"finish_reason": "length", "message": {"content": ""}}]},
        )

    client = _client(length)
    try:
        client.complete(_REQUEST)
    except ReaderError as exc:
        assert exc.kind == "invalid"
    else:
        raise AssertionError("length")

    def refusal(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "choices": [
                    {"finish_reason": "stop", "message": {"content": None, "refusal": "no"}}
                ]
            },
        )

    try:
        _client(refusal).complete(_REQUEST)
    except ReaderError as exc:
        assert exc.kind == "refused"
    else:
        raise AssertionError("refusal")


def test_retries_honor_retry_after() -> None:
    calls = {"n": 0}
    slept: list[float] = []

    def handler(_request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] < 3:
            return httpx.Response(429, headers={"Retry-After": "2"})
        return httpx.Response(
            200,
            json={"choices": [{"finish_reason": "stop", "message": {"content": "{}"}}]},
        )

    client = OpenAICompatClient(
        base_url="http://example.invalid/v1",
        model="demo",
        api_key="secret",
        token_param="max_tokens",
        json_mode="none",
        transport=httpx.MockTransport(handler),
        sleep=slept.append,
    )

    assert client.complete(_REQUEST) == "{}"
    assert calls["n"] == 3
    assert slept == [2.0, 2.0]


def test_missing_key_is_not_sent_and_401_is_unavailable() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert "authorization" not in {key.lower() for key in request.headers}
        return httpx.Response(401)

    client = OpenAICompatClient(
        base_url="http://example.invalid/v1",
        model="demo",
        api_key=None,
        token_param="max_tokens",
        json_mode="none",
        transport=httpx.MockTransport(handler),
        sleep=lambda _seconds: None,
    )
    try:
        client.complete(_REQUEST)
    except ReaderError as exc:
        assert exc.kind == "unavailable"
        assert exc.detail == "401"
        assert "user" not in str(exc)
    else:
        raise AssertionError("401")
