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


def test_wheel_contains_rules_selftest_and_schema(installed_python: Path):
    listed = subprocess.run(
        [
            str(installed_python),
            "-P",
            "-c",
            (
                "from importlib.resources import files; root = files('skill_warden');"
                "print((root / 'rules' / 'memory.yaml').is_file());"
                "print((root / 'selftest' / 'clean' / 'SKILL.md').is_file());"
                "print((root / 'schema' / 'history.sql').is_file())"
            ),
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    assert listed.returncode == 0, listed.stderr
    assert listed.stdout.splitlines() == ["True", "True", "True"]


def test_installed_cli_help_version_and_doctor(installed_python: Path, tmp_path: Path):
    env = _installed_env(installed_python, tmp_path / "home")
    cli = installed_python.parent / "skill-warden"
    version = subprocess.run(
        [str(cli), "--version"],
        check=False,
        capture_output=True,
        text=True,
        env=env,
    )
    help_text = subprocess.run(
        [str(cli), "--help"],
        check=False,
        capture_output=True,
        text=True,
        env=env,
    )
    doctor = subprocess.run(
        [str(cli), "doctor"],
        check=False,
        capture_output=True,
        text=True,
        env=env,
    )
    assert version.returncode == 0, version.stderr
    assert version.stdout.strip() == "skill-warden 0.1.0"
    assert help_text.returncode == 0, help_text.stderr
    assert "review" in help_text.stdout
    assert doctor.returncode == 0, doctor.stderr
    assert "doctor: ok" in doctor.stderr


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


def _env_secrets_absent(stdout: str, stderr: str) -> bool:
    for name, value in os.environ.items():
        upper = name.upper()
        if not any(part in upper for part in ("KEY", "TOKEN", "SECRET", "PASSWORD")):
            continue
        if len(value) > 8 and (value in stdout or value in stderr):
            return False
    return True
