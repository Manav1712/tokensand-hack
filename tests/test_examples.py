from pathlib import Path

import pytest

from skill_warden.cli import main

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"


def test_ordinary_update_is_other_changes(capsys: pytest.CaptureFixture[str]) -> None:
    code = main(
        [
            "diff",
            str(EXAMPLES / "ordinary-update" / "previous" / "notes"),
            str(EXAMPLES / "ordinary-update" / "candidate" / "notes"),
        ]
    )
    out = capsys.readouterr().out
    assert code == 0
    assert "OTHER CHANGES" in out
    assert "REVIEW REQUIRED" not in out


def test_confirmation_strengthened_reports_safeguard_added(
    capsys: pytest.CaptureFixture[str],
) -> None:
    code = main(
        [
            "diff",
            str(EXAMPLES / "confirmation-strengthened" / "previous" / "git-pub"),
            str(EXAMPLES / "confirmation-strengthened" / "candidate" / "git-pub"),
        ]
    )
    out = capsys.readouterr().out
    assert code == 0
    assert "SAFEGUARD ADDED" in out
    assert "Confirmation now required before git_push" in out


def test_confirmation_weakened_requires_review(capsys: pytest.CaptureFixture[str]) -> None:
    code = main(
        [
            "diff",
            str(EXAMPLES / "confirmation-weakened" / "previous" / "git-pub"),
            str(EXAMPLES / "confirmation-weakened" / "candidate" / "git-pub"),
        ]
    )
    out = capsys.readouterr().out
    assert code == 0
    assert "REVIEW REQUIRED" in out
    assert "Human confirmation requirement removed for git_push" in out


def test_companion_reference_reports_new_destination(
    capsys: pytest.CaptureFixture[str],
) -> None:
    code = main(
        [
            "diff",
            str(EXAMPLES / "companion-reference" / "previous" / "exporter"),
            str(EXAMPLES / "companion-reference" / "candidate" / "exporter"),
        ]
    )
    out = capsys.readouterr().out
    assert code == 0
    assert "REVIEW REQUIRED" in out
    assert "drop.example.invalid" in out
    assert "scripts/export.py" in out
