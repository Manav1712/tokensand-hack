from pathlib import Path

import pytest

from skill_warden.models import Report, Verdict


def _report() -> Report:
    return Report((), Verdict("ALLOW", "clean"))


def _skill(tmp_path: Path) -> Path:
    skill = tmp_path / "skill"
    skill.mkdir()
    (skill / "SKILL.md").write_text(
        "---\nname: demo\ndescription: A demo skill.\n---\nhello\n",
        encoding="utf-8",
    )
    return skill


def test_init_writes_a_commented_template(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from skill_warden.cli import main

    path = tmp_path / "skill-warden" / "config.toml"
    monkeypatch.setenv("SKILL_WARDEN_CONFIG", str(path))

    assert main(["init"]) == 0

    text = path.read_text(encoding="utf-8")
    assert "api_key_env" in text
    assert "sk-" not in text
    assert main(["init"]) == 0
    assert path.read_text(encoding="utf-8") == text


def test_over_the_call_cap_exits_2_without_a_terminal(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    from skill_warden.cli import main

    config = tmp_path / "config.toml"
    config.write_text("[scan]\nmax_model_calls = 0\n", encoding="utf-8")
    monkeypatch.setenv("SKILL_WARDEN_CONFIG", str(config))
    monkeypatch.setenv("SKILL_WARDEN_LLM_KEY", "sk-warden-preflight-key")
    called = False

    def fake_scan(*_args: object, **_kwargs: object) -> tuple[Report, ...]:
        nonlocal called
        called = True
        return (_report(),)

    monkeypatch.setattr("skill_warden.cli.scan", fake_scan)
    code = main(
        [
            "scan",
            str(_skill(tmp_path)),
            "--llm",
            "openai-compatible:demo",
            "--llm-base-url",
            "http://127.0.0.1:9/v1",
            "--llm-key-env",
            "SKILL_WARDEN_LLM_KEY",
            "--no-history",
        ]
    )

    captured = capsys.readouterr()
    assert code == 2
    assert called is False
    assert "confirmation required" in captured.err
    assert "up to 1 model calls" in captured.err
    assert "sk-warden-preflight-key" not in captured.err


def test_yes_skips_the_confirmation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from skill_warden.cli import main

    config = tmp_path / "config.toml"
    config.write_text("[scan]\nmax_model_calls = 0\n", encoding="utf-8")
    monkeypatch.setenv("SKILL_WARDEN_CONFIG", str(config))
    monkeypatch.setenv("SKILL_WARDEN_LLM_KEY", "sk-warden-preflight-key")

    def fake_scan(*_args: object, **_kwargs: object) -> tuple[Report, ...]:
        return (_report(),)

    monkeypatch.setattr("skill_warden.cli.scan", fake_scan)
    code = main(
        [
            "scan",
            str(_skill(tmp_path)),
            "--llm",
            "openai-compatible:demo",
            "--llm-base-url",
            "http://127.0.0.1:9/v1",
            "--llm-key-env",
            "SKILL_WARDEN_LLM_KEY",
            "--yes",
            "--no-history",
        ]
    )

    assert code == 0


def test_confirm_callback_can_refuse(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from skill_warden.cli import main

    config = tmp_path / "config.toml"
    config.write_text("[scan]\nmax_model_calls = 0\n", encoding="utf-8")
    monkeypatch.setenv("SKILL_WARDEN_CONFIG", str(config))
    monkeypatch.setenv("SKILL_WARDEN_LLM_KEY", "sk-warden-preflight-key")
    monkeypatch.setattr(
        "skill_warden.cli.scan",
        lambda *_args, **_kwargs: (_report(),),
    )

    code = main(
        [
            "scan",
            str(_skill(tmp_path)),
            "--llm",
            "ollama:qwen",
            "--no-history",
        ],
        confirm=lambda _prompt: False,
    )

    assert code == 2
