"""Every bundled rule is reachable from a fixture through real Semgrep."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import yaml

from skill_warden.static.rules import bundled_configs
from skill_warden.static.semgrep import resolve_binary, scan

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "fixtures" / "rules"


def rule_ids() -> list[str]:
    found: list[str] = []
    for path in bundled_configs():
        loaded = yaml.safe_load(path.read_text(encoding="utf-8"))
        for rule in loaded["rules"]:
            found.append(rule["id"])
    return found


def _matched(rule_id: str, path: Path, work: Path) -> bool:
    work.mkdir()
    result = scan([path], bundled_configs(), work, timeout=30)
    return any(item.rule_id.endswith(rule_id) for item in result.findings)


def test_every_rule_has_two_positives_and_two_negatives() -> None:
    for rule_id in rule_ids():
        if rule_id == "warden-liveness":
            continue
        directory = FIXTURES / rule_id
        positives = sorted(directory.glob("positive-*"))
        negatives = sorted(directory.glob("negative-*"))
        assert len(positives) >= 2, rule_id
        assert len(negatives) >= 2, rule_id


def test_positives_emit_their_rule(tmp_path: Path) -> None:
    for rule_id in rule_ids():
        if rule_id == "warden-liveness":
            continue
        for path in sorted((FIXTURES / rule_id).glob("positive-*")):
            assert _matched(rule_id, path, tmp_path / f"{rule_id}-{path.name}"), (rule_id, path.name)


def test_negatives_do_not_emit_their_rule(tmp_path: Path) -> None:
    for rule_id in rule_ids():
        if rule_id == "warden-liveness":
            continue
        for path in sorted((FIXTURES / rule_id).glob("negative-*")):
            assert not _matched(rule_id, path, tmp_path / f"{rule_id}-{path.name}"), (
                rule_id,
                path.name,
            )


def test_liveness_rule_matches_its_fixture() -> None:
    binary = resolve_binary(None, Path(sys.executable), shutil.which)
    assert binary is not None
    target = FIXTURES / "warden-liveness" / "positive-1.txt"
    config = next(path for path in bundled_configs() if path.name == "liveness.yaml")
    completed = subprocess.run(
        [
            str(binary),
            "scan",
            "--json",
            "--metrics=off",
            "--disable-version-check",
            "--config",
            str(config),
            str(target),
        ],
        check=False,
        capture_output=True,
        text=True,
        timeout=30,
    )
    payload = json.loads(completed.stdout)
    checks = [item.get("check_id", "") for item in payload.get("results", [])]
    assert any(check.endswith("warden-liveness") for check in checks)
