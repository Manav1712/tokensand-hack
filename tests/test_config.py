from pathlib import Path

import pytest

from skill_warden.config import ConfigError, load_config
from skill_warden.paths import config_file


def test_missing_file_is_the_defaults(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SKILL_WARDEN_CONFIG", str(tmp_path / "missing.toml"))

    config = load_config()

    assert config.llm is None
    assert config.scan.max_model_calls == 50
    assert config.scan.history is True


def test_unknown_key_names_the_path(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_text("[scan]\nnope = true\n", encoding="utf-8")

    with pytest.raises(ConfigError) as caught:
        load_config(path)

    assert caught.value.key_path == "scan.nope"
    assert str(caught.value) == "scan.nope"


def test_literal_key_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_text(
        '[llm]\nprovider = "openai"\nmodel = "m"\napi_key_env = "sk-live"\n',
        encoding="utf-8",
    )

    with pytest.raises(ConfigError) as caught:
        load_config(path)

    assert caught.value.key_path == "llm.api_key_env"


def test_variable_name_is_kept(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_text(
        '[llm]\nprovider = "ollama"\nmodel = "qwen"\napi_key_env = "OPENAI_API_KEY"\n',
        encoding="utf-8",
    )

    config = load_config(path)

    assert config.llm is not None
    assert config.llm.api_key_env == "OPENAI_API_KEY"


def test_project_file_is_ignored(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / ".skill-warden.toml").write_text("[scan]\nnope = true\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    monkeypatch.delenv("SKILL_WARDEN_CONFIG", raising=False)

    assert load_config().llm is None
    assert config_file() == tmp_path / "xdg" / "skill-warden" / "config.toml"


@pytest.mark.parametrize(
    ("text", "key"),
    [
        ("[", "config"),
        ("[scan]\ntimeout_seconds = \"nope\"\n", "scan.timeout_seconds"),
        ("[scan]\ntimeout_seconds = true\n", "scan.timeout_seconds"),
        ("[scan]\nshort_circuit = \"yes\"\n", "scan.short_circuit"),
        ("[intake]\nmax_files = true\n", "intake.max_files"),
        ("[static]\nextra_configs = \"rules.yaml\"\n", "static.extra_configs"),
        ("[static]\nsemgrep_path = 1\n", "static.semgrep_path"),
        ("[static]\ntimeout_seconds = true\n", "static.timeout_seconds"),
        ('[llm]\nprovider = "nope"\nmodel = "m"\n', "llm.provider"),
        ('[llm]\nprovider = "ollama"\nmodel = ""\n', "llm.model"),
        ("[llm]\nprovider = 1\n", "llm.provider"),
        ('[llm]\nprovider = "ollama"\nmodel = "m"\nbase_url = 1\n', "llm.base_url"),
        (
            '[llm]\nprovider = "ollama"\nmodel = "m"\njson_mode = "weird"\n',
            "llm.json_mode",
        ),
        (
            '[llm]\nprovider = "ollama"\nmodel = "m"\nmax_output_tokens = true\n',
            "llm.max_output_tokens",
        ),
        (
            '[llm]\nprovider = "ollama"\nmodel = "m"\ntemperature = "hot"\n',
            "llm.temperature",
        ),
        (
            '[llm]\nprovider = "ollama"\nmodel = "m"\nrefusal_fallback = "yes"\n',
            "llm.refusal_fallback",
        ),
        (
            '[llm]\nprovider = "ollama"\nmodel = "m"\napi_key_env = "1KEY"\n',
            "llm.api_key_env",
        ),
        (
            '[llm]\nprovider = "ollama"\nmodel = "m"\napi_key_env = "ghp_example"\n',
            "llm.api_key_env",
        ),
        ("[detonation]\nmemory = 256\n", "detonation.memory"),
        ("[discovery]\nroots = \"~/.claude/skills\"\n", "discovery.roots"),
        ("scan = \"nope\"\n", "scan"),
    ],
)
def test_invalid_values_name_the_key(tmp_path: Path, text: str, key: str) -> None:
    path = tmp_path / "config.toml"
    path.write_text(text, encoding="utf-8")

    with pytest.raises(ConfigError) as caught:
        load_config(path)

    assert caught.value.key_path == key


def test_cli_reports_the_key_path(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    from skill_warden.cli import main

    path = tmp_path / "config.toml"
    path.write_text("[tool]\nversion = 1\n", encoding="utf-8")
    skill = tmp_path / "skill"
    skill.mkdir()
    (skill / "SKILL.md").write_text("---\nname: a\ndescription: b\n---\nhello\n", encoding="utf-8")

    code = main(["scan", str(skill), "--config", str(path), "--no-history"])

    assert code == 2
    assert "tool" in capsys.readouterr().err


def test_config_options_are_wired_and_llm_is_not_implicit(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from skill_warden.cli import main
    from skill_warden.models import Report, Verdict

    path = tmp_path / "config.toml"
    path.write_text(
        "[scan]\n"
        "timeout_seconds = 12\n"
        "short_circuit = false\n"
        "history = false\n"
        "[intake]\n"
        "max_files = 10\n"
        "max_total_bytes = 2048\n"
        "max_file_bytes = 1024\n"
        "[static]\n"
        "timeout_seconds = 15\n"
        'semgrep_path = "/custom/semgrep"\n'
        "[llm]\n"
        'provider = "openai"\n'
        'model = "gpt-5"\n',
        encoding="utf-8",
    )
    skill = tmp_path / "skill"
    skill.mkdir()
    (skill / "SKILL.md").write_text("---\nname: a\ndescription: b\n---\nhello\n", encoding="utf-8")
    seen: dict[str, object] = {}

    def fake_scan(paths, **kwargs: object):
        seen.update(kwargs)
        return (Report((), Verdict("ALLOW", "clean")),)

    monkeypatch.setattr("skill_warden.cli.scan", fake_scan)

    code = main(["scan", str(skill), "--config", str(path)])

    assert code == 0
    assert seen["llm"] is None
    assert seen["timeout"] == 12.0
    assert seen["full"] is True
    assert seen["history"] is False
    assert seen["max_files"] == 10
    assert seen["max_total_bytes"] == 2048
    assert seen["max_file_bytes"] == 1024
    assert seen["static_timeout"] == 15.0
    assert seen["semgrep_path"] == Path("/custom/semgrep")
