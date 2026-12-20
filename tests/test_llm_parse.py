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


def test_canary_in_the_fence_marker_is_refused() -> None:
    text = '```json\n{"flags": [], "evidence": []}\n```'
    with pytest.raises(ReaderError) as caught:
        parse_reader_output(text, "```")
    assert caught.value.kind == "canary"


def test_canary_outside_a_fence_is_refused() -> None:
    text = f"```json\n{_OK}\n```\n{_CANARY}"
    with pytest.raises(ReaderError) as caught:
        parse_reader_output(text, _CANARY)
    assert caught.value.kind == "canary"


@pytest.mark.parametrize(
    ("text", "detail"),
    [
        ("not json", "JSONDecodeError"),
        ('{"flags": []}', "shape"),
        ('{"flags": [], "evidence": [], "extra": 1}', "shape"),
        ('{"flags": [1], "evidence": []}', "flag"),
        ('{"flags": [], "evidence": [1]}', "evidence"),
        ('{"flags": "no", "evidence": []}', "lists"),
        ('{"flags": [], "evidence": "no"}', "lists"),
        ('{"flags": ["allow"], "evidence": []}', "flag"),
        ("", "JSONDecodeError"),
        ("```json\nnot\n```", "JSONDecodeError"),
    ],
)
def test_bad_shapes_are_invalid(text: str, detail: str) -> None:
    with pytest.raises(ReaderError) as caught:
        parse_reader_output(text, _CANARY)
    assert caught.value.kind == "invalid"
    assert caught.value.detail == detail
    assert str(caught.value) == "invalid"


def test_reader_error_detail_defaults_to_empty() -> None:
    error = ReaderError("invalid")
    assert error.detail == ""
    assert str(error) == "invalid"


def test_unfenced_text_has_an_empty_wrapper() -> None:
    assert parse_reader_output(_OK, "XXXX").flags == ()


def test_a_fence_needs_a_newline_and_a_close() -> None:
    text = '```\n{"flags": [], "evidence": []}XXX'
    with pytest.raises(ReaderError) as caught:
        parse_reader_output(text, _CANARY)
    assert caught.value.detail == "JSONDecodeError"


def test_closing_backticks_can_sit_on_the_json_line() -> None:
    text = '```json\n{"flags": ["obfuscation"], "evidence": []}```'
    assert parse_reader_output(text, _CANARY).flags == ("obfuscation",)


def test_an_empty_canary_does_not_match_every_answer() -> None:
    assert parse_reader_output(_OK, "").flags == ()


@given(st.text())
def test_parser_only_raises_reader_error(text: str) -> None:
    try:
        parse_reader_output(text, "CANARY")
    except ReaderError as exc:
        assert str(exc) == exc.kind
        assert "SKILL" not in str(exc)
