import subprocess
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

from skill_warden.detonate.stage import detonate_skill


class _Done:
    def __init__(self, returncode: int) -> None:
        self.returncode = returncode
        self.stdout = ""
        self.stderr = ""


@contextmanager
def _session():
    yield SimpleNamespace(sink_ip="10.1.1.2", network_name="sw-abcd")


def _patch(monkeypatch, run) -> None:
    monkeypatch.setattr("skill_warden.detonate.stage.check_host", lambda: "ok")
    monkeypatch.setattr("skill_warden.detonate.stage.session", _session)
    monkeypatch.setattr("skill_warden.detonate.stage.subprocess.run", run)


def test_old_runtime_and_missing_docker_fail(monkeypatch) -> None:
    monkeypatch.setattr("skill_warden.detonate.stage.check_host", lambda: "runc_too_old")
    assert detonate_skill(Path(".")).findings[0].rule_id == "isolation_failed"

    monkeypatch.setattr("skill_warden.detonate.stage.check_host", lambda: "docker_unavailable")
    assert detonate_skill(Path(".")).findings[0].rule_id == "detonation_unavailable"


def test_image_build_failure_is_unavailable(monkeypatch) -> None:
    _patch(monkeypatch, lambda *_args, **_kwargs: _Done(1))

    assert detonate_skill(Path(".")).findings[0].rule_id == "detonation_unavailable"


def test_jail_errors_are_failures(monkeypatch, tmp_path: Path) -> None:
    def timeout(argv, **_kwargs):
        if argv[:3] == ["docker", "image", "inspect"]:
            return _Done(0)
        raise subprocess.TimeoutExpired(argv, 90)

    _patch(monkeypatch, timeout)
    assert detonate_skill(tmp_path).findings[0].rule_id == "detonation_failed"

    def nonzero(argv, **_kwargs):
        if argv[:3] == ["docker", "image", "inspect"]:
            return _Done(0)
        raise OSError("docker")

    _patch(monkeypatch, nonzero)
    assert detonate_skill(tmp_path).findings[0].rule_id == "detonation_failed"

    def failed(argv, **_kwargs):
        if argv[:3] == ["docker", "image", "inspect"]:
            return _Done(0)
        return _Done(2)

    _patch(monkeypatch, failed)
    assert detonate_skill(tmp_path).findings[0].rule_id == "detonation_failed"


def test_a_built_image_can_pass(monkeypatch, tmp_path: Path) -> None:
    def run(argv, **_kwargs):
        if argv[:2] == ["docker", "build"]:
            return _Done(0)
        if argv[:3] == ["docker", "image", "inspect"]:
            return _Done(1)
        return _Done(0)

    _patch(monkeypatch, run)
    result = detonate_skill(tmp_path)

    assert result.status == "ok"
    assert result.findings[0].rule_id == "jail.ok"
