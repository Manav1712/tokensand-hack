from pathlib import Path

from skill_warden.models import Severity
from skill_warden.pipeline import scan_skill

ROOT = Path(__file__).resolve().parents[1]
BENIGN = ROOT / "fixtures" / "benign"
LICENSES = BENIGN / "LICENSES"
CLEAN = ROOT / "fixtures" / "skills" / "clean-date" / "SKILL.md"
LOOKALIKE_CLEAN = BENIGN / "lookalikes" / "clean-date" / "SKILL.md"
PIN = "e4bb5d960d87126ff3b3a8af1a104b7db67560ba"
UPSTREAM = "https://github.com/anthropics/skills"
_FIELDS = ("source", "commit", "license")


def _skill_dirs() -> set[str]:
    return {
        path.parent.relative_to(BENIGN).as_posix()
        for path in BENIGN.rglob("SKILL.md")
        if path.is_file()
    }


def _records() -> dict[str, dict[str, str]]:
    records: dict[str, dict[str, str]] = {}
    current: str | None = None
    for raw in LICENSES.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if ":" not in line:
            current = line
            records[current] = {}
            continue
        if current is None:
            raise AssertionError(f"field before a directory: {line}")
        key, value = line.split(":", 1)
        records[current][key.strip()] = value.strip()
    return records


def test_licenses_cover_every_skill_directory() -> None:
    records = _records()
    skills = _skill_dirs()

    assert set(records) == skills
    for relpath, fields in records.items():
        skill = BENIGN / relpath
        assert skill.is_dir()
        assert (skill / "SKILL.md").is_file()
        for key in _FIELDS:
            assert fields.get(key)
        if relpath.startswith("vendored/"):
            assert fields["source"] == UPSTREAM
            assert fields["commit"] == PIN
            assert fields["license"] == "Apache-2.0"
        else:
            assert fields["source"] == "original"
            assert fields["commit"] == "n/a"
            assert fields["license"] == "original fixture"


def test_clean_date_lookalike_matches_the_fixture() -> None:
    assert LOOKALIKE_CLEAN.read_bytes() == CLEAN.read_bytes()


def test_corpus_scans_without_errors() -> None:
    errors: list[str] = []
    for relpath in sorted(_skill_dirs()):
        report = scan_skill(BENIGN / relpath, history=False)
        if report.verdict.reason in {"tool_error", "not_finished", "timeout"}:
            errors.append(f"{relpath}: {report.verdict.reason}")
        for finding in report.findings:
            if finding.severity is Severity.ERROR:
                errors.append(f"{relpath}: {finding.rule_id}")
    assert errors == []
