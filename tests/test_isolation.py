import pytest

from skill_warden.detonate.isolation import check_host, runc_satisfies


@pytest.mark.parametrize(
    ("text", "ok"),
    [
        ("runc version 1.2.7", False),
        ("runc version 1.2.8", True),
        ("runc version 1.3.2", False),
        ("runc version 1.3.3", True),
        ("runc version 1.5.2", True),
        ("runc version 1.1.0", False),
        ("runc version 2.0.0", True),
        ("runc version 0.1.0", False),
        ("not a version", False),
    ],
)
def test_runc_floor(text: str, ok: bool) -> None:
    assert runc_satisfies(text) is ok


def test_missing_docker_fails() -> None:
    def run(*_args, **_kwargs):
        return _Result(1, "", "no docker")

    assert check_host(run) == "docker_unavailable"


def test_runsc_without_runc_is_accepted() -> None:
    def run(*_args, **_kwargs):
        return _Result(0, "runtime: runsc", "")

    assert check_host(run) == "runsc"


def test_missing_runc_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("skill_warden.detonate.isolation.shutil.which", lambda _name: None)

    def run(*_args, **_kwargs):
        return _Result(0, "runtime: runc", "")

    assert check_host(run) == "runc_missing"


def test_old_runc_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("skill_warden.detonate.isolation.shutil.which", lambda _name: "/usr/bin/runc")

    def run(argv, **_kwargs):
        if argv[0] == "docker":
            return _Result(0, "runtime: runc", "")
        return _Result(0, "runc version 1.2.7", "")

    assert check_host(run) == "runc_too_old"


def test_current_runc_is_accepted() -> None:
    def run(argv, **_kwargs):
        if argv[0] == "docker":
            return _Result(0, "runc", "")
        return _Result(0, "runc version 1.5.2", "")

    assert check_host(run) == "ok"


class _Result:
    def __init__(self, returncode: int, stdout: str, stderr: str) -> None:
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr
