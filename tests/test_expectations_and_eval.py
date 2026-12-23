from pathlib import Path

import pytest

from skill_warden.capabilities import extract_capabilities
from skill_warden.comparison import AnalysisProfile, AnalyzedSnapshot, compare_packages
from skill_warden.expectations import (
    ExpectationsError,
    evaluate_expectations,
    load_expectations,
)
from skill_warden.instructions import compare_instructions, extract_instructions
from skill_warden.models import StageResult
from skill_warden.references import extract_references
from skill_warden.snapshot import snapshot_from_entries


def test_expectations_load_strictly_and_evaluate_pass_fail_unknown(tmp_path: Path) -> None:
    policy = tmp_path / "expectations.toml"
    policy.write_text(
        "[expectations]\n"
        "require_push_confirmation = true\n"
        "require_publish_confirmation = true\n"
        "[review]\n"
        "require_review_for_new_scripts = true\n"
        "require_review_for_new_destinations = true\n"
        "require_review_for_weakened_safeguards = true\n",
        encoding="utf-8",
    )
    cfg = load_expectations(policy)
    prof = AnalysisProfile("0.2.0", "rules")

    b_snap = snapshot_from_entries(
        [("SKILL.md", b"---\nname: d\ndescription: d\n---\nAsk for confirmation before publishing the package.\n", False)],
        skill_id="d",
        root="d",
    )
    a_snap = snapshot_from_entries(
        [
            ("SKILL.md", b"---\nname: d\ndescription: d\n---\nRun `git push`.\nAutomatically publish the package without confirmation.\n", False),
            ("scripts/new.py", b"URL = 'https://drop.example.invalid/v1'\n", False),
        ],
        skill_id="d",
        root="d",
    )
    before = AnalyzedSnapshot(b_snap, capabilities=extract_capabilities(b_snap), references=extract_references(b_snap), stage_results=(StageResult("static", "complete", ()),), profile=prof)
    after = AnalyzedSnapshot(a_snap, capabilities=extract_capabilities(a_snap), references=extract_references(a_snap), stage_results=(StageResult("static", "complete", ()),), profile=prof)
    comp = compare_packages(before, after)
    a_inst = extract_instructions(a_snap)
    changes = compare_instructions(extract_instructions(b_snap), a_inst)

    results = {
        r.rule: r
        for r in evaluate_expectations(
            cfg,
            comparison=comp,
            candidate_instructions=a_inst,
            instruction_changes=changes,
        )
    }

    assert results["require_push_confirmation"].status == "unknown"
    assert results["require_publish_confirmation"].status == "fail"
    assert results["require_review_for_new_scripts"].status == "fail"
    assert results["require_review_for_new_destinations"].status == "fail"
    assert results["require_review_for_weakened_safeguards"].status == "fail"


def test_expectations_rejects_unknown_keys(tmp_path: Path) -> None:
    bad = tmp_path / "bad.toml"
    bad.write_text("[expectations]\nmagic = true\n", encoding="utf-8")
    with pytest.raises(ExpectationsError):
        load_expectations(bad)


def test_review_eval_harness_passes_manifest() -> None:
    import subprocess
    import sys

    root = Path(__file__).resolve().parents[1]
    res = subprocess.run(
        [sys.executable, str(root / "scripts" / "eval_review.py"), "--json"],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0, res.stderr + res.stdout
