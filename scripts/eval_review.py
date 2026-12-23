"""Automated reproducible evaluation harness for Skill Warden change review."""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from skill_warden import __version__
from skill_warden.capabilities import extract_capabilities
from skill_warden.comparison import AnalysisProfile, AnalyzedSnapshot, compare_packages
from skill_warden.git_review import SkillReviewItem
from skill_warden.instructions import compare_instructions, extract_instructions
from skill_warden.models import StageResult
from skill_warden.references import extract_references
from skill_warden.reporting import item_needs_review
from skill_warden.snapshot import snapshot_from_entries
from skill_warden.static.rules import rules_sha256


def run_eval(manifest_path: Path) -> dict[str, object]:
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    profile = AnalysisProfile(tool_version=__version__, rules_sha256=rules_sha256())
    results: list[dict[str, object]] = []
    material_total = 0
    material_hit = 0
    routine_total = 0
    routine_escalated = 0
    evidence_total = 0
    evidence_valid = 0

    for case in data["cases"]:
        started = time.monotonic()
        before_entries = [(k, v.encode("utf-8"), False) for k, v in case["before"].items()]
        after_entries = [(k, v.encode("utf-8"), False) for k, v in case["after"].items()]
        b_snap = snapshot_from_entries(before_entries, skill_id=case["id"], root=case["id"])
        a_snap = snapshot_from_entries(after_entries, skill_id=case["id"], root=case["id"])
        before = AnalyzedSnapshot(
            snapshot=b_snap,
            capabilities=extract_capabilities(b_snap),
            references=extract_references(b_snap),
            stage_results=(StageResult("static", "complete", ()),),
            profile=profile,
        )
        after = AnalyzedSnapshot(
            snapshot=a_snap,
            capabilities=extract_capabilities(a_snap),
            references=extract_references(a_snap),
            stage_results=(StageResult("static", "complete", ()),),
            profile=profile,
        )
        comp = compare_packages(before, after)
        inst_changes = compare_instructions(
            extract_instructions(b_snap),
            extract_instructions(a_snap),
        )
        item = SkillReviewItem(
            skill_id=case["id"],
            status="unchanged" if comp.unchanged else "changed",
            base_root=case["id"],
            head_root=case["id"],
            comparison=comp,
            instruction_changes=inst_changes,
        )
        observed_review = item_needs_review(item)
        observed_kinds = [c.kind.value for c in inst_changes]
        expected_review = bool(case["expect_review_required"])
        expected_kind = case["expect_instruction_kind"]

        kind_ok = expected_kind is None or expected_kind in observed_kinds
        passed = (observed_review == expected_review) and kind_ok

        if expected_review:
            material_total += 1
            if observed_review and kind_ok:
                material_hit += 1
        else:
            routine_total += 1
            if observed_review:
                routine_escalated += 1

        for c in inst_changes:
            for loc in (*c.before_evidence, *c.after_evidence):
                evidence_total += 1
                if loc.file in case["before"] or loc.file in case["after"]:
                    evidence_valid += 1

        elapsed_ms = int((time.monotonic() - started) * 1000)
        results.append(
            {
                "id": case["id"],
                "split": case["split"],
                "category": case["category"],
                "passed": passed,
                "expected_review_required": expected_review,
                "observed_review_required": observed_review,
                "expected_instruction_kind": expected_kind,
                "observed_instruction_kinds": observed_kinds,
                "elapsed_ms": elapsed_ms,
            }
        )

    return {
        "schema": "skill-warden/review-eval-results@1",
        "tool_version": __version__,
        "rules_sha256": rules_sha256(),
        "cases_total": len(results),
        "cases_passed": sum(1 for r in results if r["passed"]),
        "metrics": {
            "material_change_recall": material_hit / material_total if material_total else 1.0,
            "routine_false_escalation_rate": (
                routine_escalated / routine_total if routine_total else 0.0
            ),
            "valid_evidence_location_rate": (
                evidence_valid / evidence_total if evidence_total else 1.0
            ),
            "default_external_model_calls": 0,
        },
        "results": results,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="eval_review")
    parser.add_argument(
        "--manifest",
        type=Path,
        default=ROOT / "eval" / "review_manifest.json",
    )
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    report = run_eval(args.manifest)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        metrics = report["metrics"]
        assert isinstance(metrics, dict)
        print(f"Review evaluation: {report['cases_passed']}/{report['cases_total']} passed")
        print(f"  material_change_recall: {metrics['material_change_recall']:.1%}")
        print(f"  routine_false_escalation_rate: {metrics['routine_false_escalation_rate']:.1%}")
        print(f"  valid_evidence_location_rate: {metrics['valid_evidence_location_rate']:.1%}")
        print(f"  default_external_model_calls: {metrics['default_external_model_calls']}")
    return 0 if report["cases_passed"] == report["cases_total"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
