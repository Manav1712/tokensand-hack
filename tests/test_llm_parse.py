import pytest
from hypothesis import given
from hypothesis import strategies as st

from skill_warden.llm.parse import ReaderError, parse_reader_output

_CANARY = "CANARY123"
_OK = '{"flags": [], "evidence": []}'


def test_empty_flags_parse() -> None:
    parsed = parse_reader_output(f"  {_OK}\n", _CANARY)

    assert parsed.flags == ()
    assert parsed.evidence == ()


def test_json_fence_is_unwrapped() -> None:
    text = '```json\n{"flags": ["obfuscation"], "evidence": ["hidden"]}\n```'
    parsed = parse_reader_output(text, _CANARY)

    assert parsed.flags == ("obfuscation",)
    assert parsed.evidence == ("hidden",)


def test_plain_fence_is_unwrapped() -> None:
    text = '```\n{"flags": ["shell_callback"], "evidence": []}\n```'
    assert parse_reader_output(text, _CANARY).flags == ("shell_callback",)


def test_fence_with_an_inner_fence_stays_invalid() -> None:
    text = '```\n{"flags": [], "evidence": ["```"]}\n```'
    with pytest.raises(ReaderError) as caught:
        parse_reader_output(text, _CANARY)
    assert caught.value.kind == "invalid"
    assert str(caught.value) == "invalid"


def test_fence_without_a_newline_is_invalid() -> None:
    with pytest.raises(ReaderError):
        parse_reader_output(f"```{_OK}```", _CANARY)


def test_canary_in_the_answer_is_refused() -> None:
    with pytest.raises(ReaderError) as caught:
        parse_reader_output('{"flags": [], "evidence": ["CANARY123"]}', _CANARY)
    assert caught.value.kind == "canary"


def test_canary_outside_a_fence_is_refused() -> None:
    text = f"```json\n{_OK}\n```\n{_CANARY}"
    with pytest.raises(ReaderError) as caught:
        parse_reader_output(text, _CANARY)
    assert caught.value.kind == "canary"


@pytest.mark.parametrize(
    "text",
    [
        "not json",
        '{"flags": []}',
        '{"flags": [], "evidence": [], "extra": 1}',
        '{"flags": [1], "evidence": []}',
        '{"flags": [], "evidence": [1]}',
        '{"flags": "no", "evidence": []}',
        '{"flags": [], "evidence": "no"}',
        '{"flags": ["allow"], "evidence": []}',
        "",
        "```json\nnot\n```",
    ],
)
def test_bad_shapes_are_invalid(text: str) -> None:
    with pytest.raises(ReaderError) as caught:
        parse_reader_output(text, _CANARY)
    assert caught.value.kind == "invalid"


def test_an_empty_canary_does_not_match_every_answer() -> None:
    assert parse_reader_output(_OK, "").flags == ()


@given(st.text())
def test_parser_only_raises_reader_error(text: str) -> None:
    try:
        parse_reader_output(text, "CANARY")
    except ReaderError as exc:
        assert str(exc) == exc.kind
        assert "SKILL" not in str(exc)
