import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.packaging

ROOT = Path(__file__).resolve().parents[1]
MEMORY = ROOT / "fixtures" / "skills" / "memory-poison" / "SKILL.md"
MEMORY_DIR = ROOT / "fixtures" / "skills" / "memory-poison"
CLEAN_DIR = ROOT / "fixtures" / "skills" / "clean-date"

_CONTEXTS = """\
from skill_warden.paths import bundled_dir
sink = bundled_dir("docker", "sink")
jail = bundled_dir("docker", "jail")
assert (sink / "Dockerfile").is_file()
assert (sink / "entrypoint.sh").is_file()
assert (sink / "http_catchall.py").is_file()
assert (jail / "Dockerfile").is_file()
assert (jail / "run-phase.sh").is_file()
print(sink.resolve())
print(jail.resolve())
"""

_SCAN = """\
import json
from pathlib import Path
from tempfile import mkdtemp
from skill_warden.static.semgrep import rule_path, scan
work = Path(mkdtemp())
result = scan([Path("SKILL.md").resolve()], [rule_path()], work, timeout=30)
print(json.dumps([finding.rule_id for finding in result.findings]))
"""


@pytest.fixture(scope="module")
def installed_python(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = tmp_path_factory.mktemp("install")
    wheel_dir = root / "wheels"
    build = subprocess.run(
        [
            sys.executable,
            "-m",
            "pip",
            "wheel",
            "--no-deps",
            "-w",
            str(wheel_dir),
            str(ROOT),
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    assert build.returncode == 0, build.stderr
    wheels = sorted(wheel_dir.glob("*.whl"))
    assert len(wheels) == 1, wheels

    venv = root / "venv"
    created = subprocess.run(
        [sys.executable, "-m", "venv", str(venv)],
        check=False,
        capture_output=True,
        text=True,
    )
    assert created.returncode == 0, created.stderr
    python = venv / "bin" / "python"
    installed = subprocess.run(
        [str(python), "-m", "pip", "install", str(wheels[0])],
        check=False,
        capture_output=True,
        text=True,
    )
    assert installed.returncode == 0, installed.stderr
    return python


def _installed_env(python: Path, home: Path) -> dict[str, str]:
    env = os.environ.copy()
    env.pop("PYTHONPATH", None)
    env["PATH"] = os.pathsep.join([str(python.parent), env.get("PATH", "")])
    env["SKILL_WARDEN_HOME"] = str(home)
    return env


def test_installed_wheel_scan_finds_memory_rule(
    installed_python: Path,
    tmp_path: Path,
):
    outside = tmp_path / "outside"
    outside.mkdir()
    shutil.copy(MEMORY, outside / "SKILL.md")
    scanned = subprocess.run(
        [str(installed_python), "-P", "-c", _SCAN],
        cwd=outside,
        check=False,
        capture_output=True,
        text=True,
        env=_installed_env(installed_python, tmp_path / "home"),
    )
    assert scanned.returncode == 0, scanned.stderr
    rule_ids = json.loads(scanned.stdout)
    assert any(str(rule_id).endswith("skill-memory-file-persistence") for rule_id in rule_ids)


def test_installed_cli_scans_copied_fixture(installed_python: Path, tmp_path: Path):
    outside = tmp_path / "outside"
    copied = outside / "memory-poison"
    shutil.copytree(MEMORY_DIR, copied)
    assert not copied.is_relative_to(ROOT)

    scanned = subprocess.run(
        [
            str(installed_python.parent / "skill-warden"),
            "scan",
            str(copied),
            "--format",
            "json",
            "--no-history",
        ],
        cwd=outside,
        check=False,
        capture_output=True,
        text=True,
        env=_installed_env(installed_python, tmp_path / "home"),
    )
    assert scanned.returncode == 20, scanned.stderr
    body = json.loads(scanned.stdout)
    assert body["schema"] == "skill-warden/scan@1"
    assert body["summary"]["worst"] == "BLOCK"
    assert body["reports"][0]["verdict"]["reason"] == "high_finding"
    assert _env_secrets_absent(scanned.stdout, scanned.stderr)


def test_installed_cli_allows_clean_date(installed_python: Path, tmp_path: Path):
    outside = tmp_path / "outside"
    copied = outside / "clean-date"
    shutil.copytree(CLEAN_DIR, copied)
    assert not copied.is_relative_to(ROOT)

    scanned = subprocess.run(
        [
            str(installed_python.parent / "skill-warden"),
            "scan",
            str(copied),
            "--format",
            "json",
            "--no-history",
        ],
        cwd=outside,
        check=False,
        capture_output=True,
        text=True,
        env=_installed_env(installed_python, tmp_path / "home"),
    )
    assert scanned.returncode == 0, scanned.stderr
    body = json.loads(scanned.stdout)
    assert body["schema"] == "skill-warden/scan@1"
    assert body["summary"]["worst"] == "ALLOW"
    assert body["reports"][0]["verdict"]["decision"] == "ALLOW"
    assert body["reports"][0]["verdict"]["reason"] == "clean"
    assert _env_secrets_absent(scanned.stdout, scanned.stderr)


def test_installed_wheel_resolves_docker_contexts(installed_python: Path, tmp_path: Path):
    outside = tmp_path / "outside"
    outside.mkdir()
    resolved = subprocess.run(
        [str(installed_python), "-P", "-c", _CONTEXTS],
        cwd=outside,
        check=False,
        capture_output=True,
        text=True,
        env=_installed_env(installed_python, tmp_path / "home"),
    )
    assert resolved.returncode == 0, resolved.stderr
    assert str(ROOT) not in resolved.stdout


def _env_secrets_absent(stdout: str, stderr: str) -> bool:
    for name, value in os.environ.items():
        upper = name.upper()
        if not any(part in upper for part in ("KEY", "TOKEN", "SECRET", "PASSWORD")):
            continue
        if len(value) > 8 and (value in stdout or value in stderr):
            return False
    return True
