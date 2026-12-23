from pathlib import Path

import pytest

from skill_warden.models import Finding, Report, Severity, Source, StageResult, Verdict


def _allow(path: Path, **_kwargs: object) -> Report:
    if path.name == "memory":
        return Report((), Verdict("BLOCK", "high_finding"))
    return Report((), Verdict("ALLOW", "clean"))


def test_doctor_passes_and_names_a_hosted_reader(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    from skill_warden.cli import main

    config = tmp_path / "config.toml"
    config.write_text(
        '[llm]\nprovider = "ollama"\nmodel = "qwen"\nbase_url = "https://example.com/v1"\n',
        encoding="utf-8",
    )
    monkeypatch.setenv("SKILL_WARDEN_CONFIG", str(config))

    assert main(["doctor"]) == 0
    err = capsys.readouterr().err
    assert "would leave this machine" in err
    assert "doctor: ok" in err


def test_doctor_reports_a_bad_config(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    from skill_warden.cli import main

    config = tmp_path / "config.toml"
    config.write_text("[\n", encoding="utf-8")
    monkeypatch.setenv("SKILL_WARDEN_CONFIG", str(config))

    assert main(["doctor"]) == 1
    assert "doctor:" in capsys.readouterr().err


def test_doctor_reports_selftest_and_reader_failures(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    from skill_warden.doctor import run_doctor

    monkeypatch.setattr("skill_warden.doctor.resolve_binary", lambda *_args, **_kwargs: None)
    assert run_doctor() == 1
    assert "semgrep missing" in capsys.readouterr().err

    monkeypatch.setattr(
        "skill_warden.doctor.resolve_binary",
        lambda *_args, **_kwargs: Path("/usr/bin/semgrep"),
    )
    def blocked(_path: Path, **_kwargs: object) -> Report:
        return Report((), Verdict("BLOCK", "high_finding"))

    monkeypatch.setattr("skill_warden.doctor.scan_skill", blocked)
    assert run_doctor() == 1
    assert "selftest/clean" in capsys.readouterr().err

    monkeypatch.setattr("skill_warden.doctor.scan_skill", _allow)
    assert run_doctor() == 0

    def memory_allows(path: Path, **_kwargs: object) -> Report:
        return Report((), Verdict("ALLOW", "clean"))

    monkeypatch.setattr("skill_warden.doctor.scan_skill", memory_allows)
    assert run_doctor() == 1
    assert "selftest/memory" in capsys.readouterr().err

    class Reader:
        def review(self, _loaded: object, _work: object) -> StageResult:
            return StageResult(
                "reader",
                "failed",
                (Finding(Source.READER, "reader_invalid", Severity.ERROR),),
            )

    def reviewed(path: Path, **kwargs: object) -> Report:
        if kwargs.get("llm") is not None:
            return Report((), Verdict("BLOCK", "reader_error", "reader_invalid"))
        return _allow(path)

    monkeypatch.setattr("skill_warden.doctor.scan_skill", reviewed)
    assert run_doctor(Reader()) == 1
    assert "reader" in capsys.readouterr().err


def test_doctor_docker_reports_unavailable(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    from skill_warden.cli import main

    monkeypatch.setattr(
        "skill_warden.doctor.resolve_binary",
        lambda *_args, **_kwargs: Path("/usr/bin/semgrep"),
    )
    monkeypatch.setattr("skill_warden.doctor.scan_skill", _allow)

    assert main(["doctor", "--docker"]) == 1
    err = capsys.readouterr().err
    assert "docker detonation" in err
    assert "doctor: ok" not in err
