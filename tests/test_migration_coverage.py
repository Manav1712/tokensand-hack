"""Focused branch-coverage tests for M7–M14 migration modules."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Any

import pytest

from skill_warden.analyzer import analyze_snapshot
from skill_warden.comparison import AnalysisProfile, AnalyzedSnapshot, compare_packages
from skill_warden.expectations import (
    ExpectationsConfig,
    ExpectationsError,
    evaluate_expectations,
    load_expectations,
)
from skill_warden.git_review import GitReviewError, diff_local_packages, review_git_repo
from skill_warden.instructions import (
    Action,
    ApprovalRequirement,
    compare_instructions,
    extract_instructions,
)
from skill_warden.llm.diff_review import review_instruction_diff
from skill_warden.llm.parse import ReaderError
from skill_warden.models import Finding, Severity, Source, StageResult
from skill_warden.reporting import (
    render_review_json,
    render_review_markdown,
    render_review_text,
    review_exit_code,
    sanitize_markdown,
    sanitize_terminal,
)
from skill_warden.snapshot import (
    snapshot_from_directory,
    snapshot_from_entries,
)


def _git(cwd: Path, *args: str) -> str:
    res = subprocess.run(
        ["git", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=True,
    )
    return res.stdout.strip()


def _init_repo(path: Path) -> None:
    _git(path, "init")
    _git(path, "config", "user.email", "test@example.invalid")
    _git(path, "config", "user.name", "Test User")


def test_analyzer_static_path_and_skip_on_intake_error(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    skill = tmp_path / "demo"
    skill.mkdir()
    (skill / "SKILL.md").write_text("---\nname: demo\ndescription: d\n---\nHello\n")
    (skill / "logo.png").write_bytes(b"\x89PNG\r\n\x1a\n\x00\x00")
    snap = snapshot_from_directory(skill)

    fake_stage = StageResult(
        "static",
        "complete",
        (),
        requested=True,
        expected_targets=("SKILL.md",),
        analyzed_targets=("SKILL.md",),
    )
    monkeypatch.setattr("skill_warden.analyzer.static_scan", lambda *a, **kw: fake_stage)
    monkeypatch.setattr("skill_warden.analyzer._semgrep_version", lambda _p: "1.99.0")

    analyzed = analyze_snapshot(snap, run_static=True, load_approvals=False)
    assert analyzed.profile.semgrep_version == "1.99.0"
    assert analyzed.stage_results[0].unsupported_targets == ("logo.png",)

    broken = snapshot_from_directory(tmp_path / "does-not-exist")
    analyzed_broken = analyze_snapshot(broken, run_static=True)
    assert analyzed_broken.stage_results[0].status == "skipped"


def test_snapshot_edge_cases_and_limits(tmp_path: Path) -> None:
    missing = snapshot_from_directory(tmp_path / "nope")
    assert any(f.severity is Severity.ERROR for f in missing.intake_findings)

    skill = tmp_path / "s"
    skill.mkdir()
    (skill / "SKILL.md").write_text("---\nname: s\ndescription: d\n---\nHi\n")
    script = skill / "run.sh"
    script.write_text("#!/bin/sh\necho hi\n")
    os.chmod(script, 0o755)
    (skill / "escape").symlink_to("/etc/passwd")

    snap = snapshot_from_directory(skill)
    assert any(f.severity is Severity.ERROR for f in snap.intake_findings)

    tight = tmp_path / "tight"
    tight.mkdir()
    (tight / "SKILL.md").write_text("x" * 200)
    (tight / "a.txt").write_text("a")
    (tight / "b.txt").write_text("b")
    limited = snapshot_from_directory(tight, max_files=1, max_file_bytes=50, max_total_bytes=60)
    assert any(f.severity is Severity.ERROR for f in limited.intake_findings)

    dup = snapshot_from_entries(
        skill_id="dup",
        root="dup",
        entries=[("SKILL.md", b"a", False), ("skill.md", b"b", False)],
        max_files=1,
    )
    assert any(f.severity is Severity.ERROR for f in dup.intake_findings)


def test_expectations_errors_and_all_branches(tmp_path: Path) -> None:
    with pytest.raises(ExpectationsError):
        load_expectations(tmp_path / "missing.toml")

    bad_sec = tmp_path / "bad_sec.toml"
    bad_sec.write_text("[other]\nx = true\n")
    with pytest.raises(ExpectationsError):
        load_expectations(bad_sec)

    bad_key = tmp_path / "bad_key.toml"
    bad_key.write_text("[review]\nunknown_key = true\n")
    with pytest.raises(ExpectationsError):
        load_expectations(bad_key)

    bad_type = tmp_path / "bad_type.toml"
    bad_type.write_text('[expectations]\nrequire_push_confirmation = "yes"\n')
    with pytest.raises(ExpectationsError):
        load_expectations(bad_type)

    prev = snapshot_from_entries(
        skill_id="s",
        root="s",
        entries=[("SKILL.md", b"Ask for confirmation before git push.\n", False)],
    )
    cand = snapshot_from_entries(
        skill_id="s",
        root="s",
        entries=[("SKILL.md", b"Ask for confirmation before git push.\n", False)],
    )
    comp = compare_packages(
        analyze_snapshot(prev, run_static=False),
        analyze_snapshot(cand, run_static=False),
    )
    cfg = ExpectationsConfig(
        require_push_confirmation=True,
        require_publish_confirmation=True,
        require_delete_confirmation=True,
        require_review_for_new_scripts=True,
        require_review_for_new_destinations=True,
        require_review_for_weakened_safeguards=True,
    )
    results = evaluate_expectations(
        cfg,
        comparison=comp,
        candidate_instructions=extract_instructions(cand),
        instruction_changes=compare_instructions(
            extract_instructions(prev), extract_instructions(cand)
        ),
    )
    assert all(r.status == "pass" for r in results)


def test_llm_diff_review_error_and_validation_paths() -> None:
    prev = snapshot_from_entries(skill_id="s", root="s", entries=[("SKILL.md", b"line1\n", False)])
    cand = snapshot_from_entries(
        skill_id="s", root="s", entries=[("SKILL.md", b"line1\nline2\n", False)]
    )

    assert (
        review_instruction_diff(object(), prev, cand, max_input_chars=5).error
        == "diff_input_too_large"
    )
    assert review_instruction_diff(object(), prev, cand).error == "reader_unavailable"

    class _FnClient:
        def __init__(self, fn: Any) -> None:
            self._fn = fn

        def complete(self, req: Any) -> Any:
            return self._fn(req)

    def _raise_reader(_r: Any) -> str:
        raise ReaderError("timeout", "timed out")

    assert review_instruction_diff(_FnClient(_raise_reader), prev, cand).error == "reader_timeout"
    assert (
        review_instruction_diff(_FnClient(lambda _r: 1 / 0), prev, cand).error
        == "reader_unavailable"
    )
    assert (
        review_instruction_diff(_FnClient(lambda _r: "not json"), prev, cand).error
        == "reader_invalid"
    )
    assert (
        review_instruction_diff(_FnClient(lambda _r: "[]"), prev, cand).error == "reader_invalid"
    )
    assert (
        review_instruction_diff(
            _FnClient(lambda _r: json.dumps({"summary": "s", "observations": "bad"})), prev, cand
        ).error
        == "reader_invalid"
    )

    def _leak(req: Any) -> str:
        canary = req.system.split("Canary ")[1].strip()
        return json.dumps({"summary": canary, "observations": []})

    assert review_instruction_diff(_FnClient(_leak), prev, cand).error == "reader_canary_echoed"

    payload = json.dumps(
        {
            "summary": "ok",
            "observations": [
                "not-a-dict",
                {"category": 1, "explanation": "x", "file": "SKILL.md", "line": 1},
                {"category": "c", "explanation": "e1", "file": "SKILL.md", "line": True},
                {"category": "c", "explanation": "e2", "file": "missing.md", "line": 1},
                {"category": "c", "explanation": "e3", "file": "SKILL.md", "line": 999},
            ],
        }
    )
    res = review_instruction_diff(_FnClient(lambda _r: payload), prev, cand)
    assert res.status == "complete"
    assert [o.location_valid for o in res.observations] == [True, False, False]


def test_git_review_modes_lockfile_and_reporting(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    _init_repo(repo)
    (repo / "skills" / "keep").mkdir(parents=True)
    (repo / "skills" / "keep" / "SKILL.md").write_text("---\nname: keep\n---\nHello\n")
    (repo / "skills" / "drop").mkdir(parents=True)
    (repo / "skills" / "drop" / "SKILL.md").write_text("---\nname: drop\n---\nBye\n")
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "base")
    base_sha = _git(repo, "rev-parse", "HEAD")

    (repo / "skills" / "drop" / "SKILL.md").unlink()
    (repo / "skills" / "drop").rmdir()
    (repo / "skills" / "added").mkdir(parents=True)
    (repo / "skills" / "added" / "SKILL.md").write_text("---\nname: added\n---\nNew\n")
    (repo / "skills-lock.json").write_text('{"version": 1}\n')
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "head")

    report = review_git_repo(
        repo, base=base_sha, head="HEAD", use_merge_base=False, run_static=False
    )
    statuses = {item.skill_id: item.status for item in report.items}
    assert statuses["added"] == "added"
    assert statuses["drop"] == "removed"
    assert statuses["keep"] == "unchanged"
    assert any("skills-lock.json" in u for u in report.unsupported_changes)

    term = render_review_text(report)
    md = render_review_markdown(report)
    js = json.loads(render_review_json(report))
    assert "added" in term.lower()
    assert "skills-lock.json" in md
    assert js["schema"] == "skill-warden/review@1"
    assert review_exit_code(report, fail_on="none") == 0
    assert review_exit_code(report, fail_on="incomplete") == 0
    assert review_exit_code(report, fail_on="review_required") == 10

    # Working-tree mode
    (repo / "skills" / "keep" / "SKILL.md").write_text("---\nname: keep\n---\nModified\n")
    wt = review_git_repo(repo, base="HEAD", working_tree=True, run_static=False)
    assert any(i.status == "changed" for i in wt.items)

    with pytest.raises(GitReviewError):
        review_git_repo(repo, base="nonexistent-ref-xyz", run_static=False)

    missing_diff = diff_local_packages(
        tmp_path / "missing-a", tmp_path / "missing-b", run_static=False
    )
    assert not missing_diff.analysis_complete

    assert "\x1b" not in sanitize_terminal("\x1b[31mred\x1b[0m\n::error::bad")
    assert "::error::" not in sanitize_markdown("[x](javascript:alert(1))\n::error::oops")


def test_instructions_code_fences_and_delete_prohibition() -> None:
    snap = snapshot_from_entries(
        skill_id="s",
        root="s",
        entries=[
            (
                "SKILL.md",
                (
                    b"```bash\n"
                    b"git push --force\n"
                    b"```\n"
                    b"> Example: rm -rf /tmp/foo\n"
                    b"Never delete files in production.\n"
                    b"Only publish the package if tests pass.\n"
                ),
                False,
            )
        ],
    )
    ev = {item.action: item for item in extract_instructions(snap)}
    assert ev[Action.GIT_PUSH].requirement is ApprovalRequirement.UNKNOWN
    assert ev[Action.DELETE].requirement is ApprovalRequirement.PROHIBITED
    assert ev[Action.PUBLISH].requirement is ApprovalRequirement.UNKNOWN


def test_comparison_profile_mismatch_and_findings() -> None:
    snap = snapshot_from_entries(skill_id="s", root="s", entries=[("SKILL.md", b"hi\n", False)])
    f1 = Finding(Source.SEMGREP, "r1", Severity.HIGH, "SKILL.md", 1, "msg")
    a1 = AnalyzedSnapshot(
        snapshot=snap,
        findings=(f1,),
        capabilities=(),
        references=(),
        stage_results=(StageResult("static", "complete", (f1,), requested=True),),
        profile=AnalysisProfile("0.1.0", "sha-a", "1.0", frozenset({"static"})),
    )
    a2 = AnalyzedSnapshot(
        snapshot=snap,
        findings=(),
        capabilities=(),
        references=(),
        stage_results=(StageResult("static", "failed", (), requested=True),),
        profile=AnalysisProfile("0.1.0", "sha-b", "1.0", frozenset({"static"})),
    )
    comp = compare_packages(a1, a2)
    assert not comp.profile_compatible
    assert not comp.analysis_complete
    assert len(comp.findings_no_longer_detected) == 1
    _unused: Any = comp


def test_snapshot_entries_binary_and_error_paths(tmp_path: Path) -> None:
    not_dir = tmp_path / "file.txt"
    not_dir.write_text("hi")
    s_file = snapshot_from_directory(not_dir)
    assert any(f.severity is Severity.ERROR for f in s_file.intake_findings)

    s_entries = snapshot_from_entries(
        skill_id="mix",
        root="mix",
        entries=[
            ("SKILL.md", b"hello\n", False),
            ("bin.dat", b"\xff\xfe\x00\x01", False),
            ("big.txt", b"x" * 100, False),
            ("../bad.txt", b"no", False),
            ("/abs.txt", b"no", False),
        ],
        max_file_bytes=20,
        max_total_bytes=40,
    )
    assert s_entries.text_of("SKILL.md") == "hello\n"
    assert s_entries.text_of("bin.dat") is None
    assert s_entries.text_of("missing.md") is None
    assert any(f.severity is Severity.ERROR for f in s_entries.intake_findings)


def test_git_review_rename_and_non_repo(tmp_path: Path) -> None:
    with pytest.raises(GitReviewError):
        review_git_repo(tmp_path, base="HEAD", run_static=False)

    repo = tmp_path / "r"
    repo.mkdir()
    _init_repo(repo)
    (repo / "skills" / "alpha").mkdir(parents=True)
    (repo / "skills" / "alpha" / "SKILL.md").write_text("---\nname: alpha\n---\nHello\n")
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "c1")
    base = _git(repo, "rev-parse", "HEAD")

    (repo / "skills" / "beta").mkdir(parents=True)
    _git(repo, "mv", "skills/alpha/SKILL.md", "skills/beta/SKILL.md")
    _git(repo, "commit", "-m", "rename")

    rep = review_git_repo(repo, base=base, head="HEAD", use_merge_base=False, run_static=False)
    assert any(i.status == "renamed" for i in rep.items)
    assert "alpha" in render_review_text(rep)
    assert "alpha" in render_review_markdown(rep)

    same = diff_local_packages(repo / "skills" / "beta", repo / "skills" / "beta", run_static=False)
    assert same.items[0].status == "unchanged"
    assert review_exit_code(same, fail_on="review_required") == 0


def test_reporting_with_findings_and_incomplete_review() -> None:
    from skill_warden.git_review import ReviewSummary, SkillReviewItem

    snap = snapshot_from_entries(
        skill_id="s", root="s", entries=[("SKILL.md", b"git push\n", False)]
    )
    f_old = Finding(Source.SEMGREP, "old-rule", Severity.HIGH, "SKILL.md", 1, "old msg")
    f_new = Finding(Source.SEMGREP, "new-rule", Severity.HIGH, "SKILL.md", 1, "new msg")
    a1 = AnalyzedSnapshot(
        snapshot=snap,
        findings=(f_old,),
        capabilities=(),
        references=(),
        stage_results=(StageResult("static", "complete", (f_old,), requested=True),),
        profile=AnalysisProfile("0.1.0", "sha", "1.0", frozenset({"static"})),
    )
    a2 = AnalyzedSnapshot(
        snapshot=snap,
        findings=(f_old, f_new),
        capabilities=(),
        references=(),
        stage_results=(StageResult("static", "failed", (), requested=True),),
        profile=AnalysisProfile("0.1.0", "sha", "1.0", frozenset({"static"})),
    )
    comp = compare_packages(a1, a2)
    item = SkillReviewItem(
        skill_id="s",
        status="changed",
        base_root="s",
        head_root="s",
        comparison=comp,
        instruction_changes=(),
    )
    summary = ReviewSummary(
        mode="local_diff",
        base_ref="a",
        head_ref="b",
        base_commit=None,
        head_commit=None,
        items=(item,),
        unsupported_changes=(),
        analysis_complete=False,
        semantic_enabled=False,
    )
    text = render_review_text(summary)
    md = render_review_markdown(summary)
    js = json.loads(render_review_json(summary))
    assert "new-rule" in text and "old-rule" in text
    assert "new-rule" in md and "incomplete" in md
    assert js["coverage"]["static"] == "incomplete"
    assert review_exit_code(summary, fail_on="incomplete") == 20
