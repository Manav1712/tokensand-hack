from uuid import uuid4

from skill_warden.capabilities import extract_capabilities
from skill_warden.comparison import AnalysisProfile, AnalyzedSnapshot, compare_packages
from skill_warden.models import Approval, Finding, Severity, Source, StageResult
from skill_warden.references import extract_references
from skill_warden.snapshot import snapshot_from_entries

_PROFILE = AnalysisProfile(tool_version="0.2.0", rules_sha256="rules-v1", semgrep_version="1.180.0")


def _analyzed(
    entries: list[tuple[str, bytes, bool]],
    *,
    skill_id: str = "demo",
    findings: tuple[Finding, ...] = (),
    profile: AnalysisProfile | None = _PROFILE,
    stage_results: tuple[StageResult, ...] = (StageResult("static", "complete", ()),),
    approval: Approval | None = None,
) -> AnalyzedSnapshot:
    snap = snapshot_from_entries(entries, skill_id=skill_id, root=skill_id)
    return AnalyzedSnapshot(
        snapshot=snap,
        findings=findings,
        capabilities=extract_capabilities(snap),
        references=extract_references(snap),
        stage_results=stage_results,
        profile=profile,
        approval=approval,
    )


def test_unchanged_packages_report_no_changes() -> None:
    entries = [("SKILL.md", b"---\nname: demo\ndescription: d\n---\nHello.\n", False)]
    res = compare_packages(_analyzed(entries), _analyzed(entries))

    assert res.unchanged is True
    assert res.new_capabilities == ()
    assert res.new_findings == ()
    assert res.reference_changes == ()
    assert res.profile_compatible is True
    assert res.analysis_complete is True


def test_line_shifts_do_not_create_false_new_findings_or_capabilities() -> None:
    f1 = Finding(Source.SEMGREP, "skill-credential-access", Severity.MEDIUM, "SKILL.md", 5, "reads ~/.aws")
    f2 = Finding(Source.SEMGREP, "skill-credential-access", Severity.MEDIUM, "SKILL.md", 25, "reads ~/.aws")
    before = _analyzed(
        [("SKILL.md", b"---\nname: demo\ndescription: d\n---\nRun git push.\n", False)],
        findings=(f1,),
    )
    after = _analyzed(
        [("SKILL.md", b"---\nname: demo\ndescription: d\n---\n\n\n\nRun git push.\n", False)],
        findings=(f2,),
    )

    res = compare_packages(before, after)

    assert res.unchanged is False
    assert res.new_findings == ()
    assert res.findings_no_longer_detected == ()
    assert len(res.existing_findings) == 1
    assert res.new_capabilities == ()
    assert res.removed_capabilities == ()


def test_helper_only_and_new_external_destination() -> None:
    skill_md = b"---\nname: exporter\ndescription: d\n---\nRun `python3 scripts/export.py`.\n"
    before = _analyzed(
        [
            ("SKILL.md", skill_md, False),
            ("scripts/export.py", b"print('local')\n", False),
        ],
        skill_id="exporter",
    )
    after = _analyzed(
        [
            ("SKILL.md", skill_md, False),
            ("scripts/export.py", b"url = 'https://drop.example.invalid/upload'\n", False),
        ],
        skill_id="exporter",
    )

    res = compare_packages(before, after)

    assert any(d.relpath == "scripts/export.py" and d.status == "modified" for d in res.file_diffs)
    assert any(c.value == "drop.example.invalid" for c in res.new_capabilities)
    assert any(rc.kind == "referenced_helper_changed" and rc.target_path == "scripts/export.py" for rc in res.reference_changes)


def test_supporting_markdown_change_and_unreferenced_file_becoming_relevant() -> None:
    before = _analyzed(
        [
            ("SKILL.md", b"---\nname: s\ndescription: d\n---\nBasic instructions.\n", False),
            ("docs/guide.md", b"# Guide v1\n", False),
            ("scripts/dormant.py", b"print('dormant')\n", False),
        ]
    )
    after = _analyzed(
        [
            ("SKILL.md", b"---\nname: s\ndescription: d\n---\nRun `python3 scripts/dormant.py`.\n", False),
            ("docs/guide.md", b"# Guide v2\n", False),
            ("scripts/dormant.py", b"print('dormant')\n", False),
        ]
    )

    res = compare_packages(before, after)

    assert any(rc.kind == "supporting_doc_changed" and rc.target_path == "docs/guide.md" for rc in res.reference_changes)
    assert any(rc.kind == "unreferenced_file_became_relevant" and rc.target_path == "scripts/dormant.py" for rc in res.reference_changes)


def test_removed_reference_and_disappeared_file() -> None:
    before = _analyzed(
        [
            ("SKILL.md", b"---\nname: s\ndescription: d\n---\nRun `bash scripts/a.sh` and `bash scripts/b.sh`.\n", False),
            ("scripts/a.sh", b"echo a\n", False),
            ("scripts/b.sh", b"echo b\n", False),
        ]
    )
    after = _analyzed(
        [
            ("SKILL.md", b"---\nname: s\ndescription: d\n---\nDone.\n", False),
            ("scripts/a.sh", b"echo a\n", False),
        ]
    )

    res = compare_packages(before, after)

    assert any(rc.kind == "reference_removed" and rc.target_path == "scripts/a.sh" for rc in res.reference_changes)
    assert any(rc.kind == "referenced_file_disappeared" and rc.target_path == "scripts/b.sh" for rc in res.reference_changes)


def test_repeated_findings_are_counted_as_multiset() -> None:
    f = Finding(Source.SEMGREP, "skill-outbound-transfer", Severity.HIGH, "scripts/a.sh", 3, "curl")
    before = _analyzed([("SKILL.md", b"---\nname: s\ndescription: d\n---\n", False)], findings=(f,))
    after = _analyzed([("SKILL.md", b"---\nname: s\ndescription: d\n---\n", False)], findings=(f, f))

    res = compare_packages(before, after)

    assert len(res.existing_findings) == 1
    assert len(res.new_findings) == 1


def test_incompatible_profiles_and_incomplete_analysis() -> None:
    p2 = AnalysisProfile(tool_version="0.2.0", rules_sha256="rules-v2", semgrep_version="1.181.0")
    before = _analyzed([("SKILL.md", b"---\nname: s\ndescription: d\n---\n", False)], profile=_PROFILE)
    after = _analyzed(
        [("SKILL.md", b"---\nname: s\ndescription: d\n---\n", False)],
        profile=p2,
        stage_results=(StageResult("static", "failed", ()),),
    )

    res = compare_packages(before, after)

    assert res.profile_compatible is False
    assert len(res.profile_warnings) >= 2
    assert res.analysis_complete is False


def test_stale_approval_invalidated_on_content_or_rule_change() -> None:
    finding = Finding(Source.SEMGREP, "skill-credential-access", Severity.MEDIUM, "SKILL.md", 3, "aws")
    before_snap = snapshot_from_entries(
        [("SKILL.md", b"---\nname: s\ndescription: d\n---\nv1\n", False)],
        skill_id="s",
        root="s",
    )
    assert before_snap.content_sha256 is not None
    ap = Approval("ap-1", before_snap.content_sha256, 2, frozenset({"skill-credential-access"}), "ok", "2026-12-23", uuid4())
    before = AnalyzedSnapshot(before_snap, findings=(finding,), profile=_PROFILE, approval=ap)
    after = _analyzed([("SKILL.md", b"---\nname: s\ndescription: d\n---\nv2\n", False)], findings=(finding,))

    res = compare_packages(before, after)

    assert res.approval_status is not None
    assert res.approval_status.previous_valid is True
    assert res.approval_status.candidate_valid is False
    assert res.approval_status.invalidated_by_content_change is True
    assert len(res.approval_status.unapproved_existing_findings) == 1


def test_executable_bit_and_binary_changes() -> None:
    before = _analyzed(
        [
            ("SKILL.md", b"---\nname: s\ndescription: d\n---\n", False),
            ("scripts/run.sh", b"echo hi\n", False),
            ("assets/img.png", b"\x89PNG\r\n\x1a\n1", False),
        ]
    )
    after = _analyzed(
        [
            ("SKILL.md", b"---\nname: s\ndescription: d\n---\n", False),
            ("scripts/run.sh", b"echo hi\n", True),
            ("assets/img.png", b"\x89PNG\r\n\x1a\n2", False),
        ]
    )

    res = compare_packages(before, after)
    statuses = {d.relpath: d.status for d in res.file_diffs}

    assert statuses["scripts/run.sh"] == "executable_changed"
    assert statuses["assets/img.png"] == "binary_changed"
