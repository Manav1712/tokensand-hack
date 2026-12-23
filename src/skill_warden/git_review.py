"""Safe Git revision resolution and object-level skill extraction.

Reads Git trees and blobs directly via read-only plumbing commands without
executing repository-controlled scripts, checkout filters, or submodule init.
"""

from __future__ import annotations

import subprocess
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Literal

from skill_warden.analyzer import analyze_snapshot
from skill_warden.comparison import AnalyzedSnapshot, ComparisonResult, compare_packages
from skill_warden.instructions import (
    InstructionChange,
    compare_instructions,
    extract_instructions,
)
from skill_warden.models import Finding, Severity, Source
from skill_warden.snapshot import (
    PackageSnapshot,
    snapshot_from_directory,
    snapshot_from_entries,
)

ReviewMode = Literal["merge_base", "explicit", "working_tree", "local_diff"]
ItemStatus = Literal["added", "removed", "changed", "renamed", "unchanged"]
_LOCKFILE_NAMES = frozenset({"skills-lock.json", "skill-lock.json", "apm.lock", "skills.lock"})


class GitReviewError(Exception):
    """Named error when Git revisions or repository state cannot be safely resolved."""


@dataclass(frozen=True)
class SkillReviewItem:
    """Comparison outcome for one skill across base and head."""

    skill_id: str
    status: ItemStatus
    base_root: str | None
    head_root: str | None
    comparison: ComparisonResult | None = None
    instruction_changes: tuple[InstructionChange, ...] = ()
    added_snapshot: AnalyzedSnapshot | None = None
    removed_snapshot: AnalyzedSnapshot | None = None


@dataclass(frozen=True)
class ReviewSummary:
    """Complete review result across one or more skills."""

    mode: ReviewMode
    base_ref: str
    head_ref: str
    base_commit: str | None
    head_commit: str | None
    items: tuple[SkillReviewItem, ...]
    unsupported_changes: tuple[str, ...] = ()
    coverage_notes: tuple[str, ...] = ()
    analysis_complete: bool = True
    semantic_enabled: bool = False


def diff_local_packages(
    previous: Path,
    candidate: Path,
    *,
    run_static: bool = True,
    extra_rules: Sequence[Path] = (),
    semgrep_path: Path | None = None,
    static_timeout: float = 60.0,
    load_approvals: bool = False,
) -> ReviewSummary:
    """Compare two local skill directories through the unified snapshot pipeline."""
    before_snap = snapshot_from_directory(previous)
    after_snap = snapshot_from_directory(candidate)
    before = analyze_snapshot(
        before_snap,
        run_static=run_static,
        extra_rules=extra_rules,
        semgrep_path=semgrep_path,
        static_timeout=static_timeout,
        load_approvals=load_approvals,
    )
    after = analyze_snapshot(
        after_snap,
        run_static=run_static,
        extra_rules=extra_rules,
        semgrep_path=semgrep_path,
        static_timeout=static_timeout,
        load_approvals=load_approvals,
    )
    comp = compare_packages(before, after)
    inst_changes = compare_instructions(
        extract_instructions(before_snap),
        extract_instructions(after_snap),
    )
    status: ItemStatus = "unchanged" if comp.unchanged else "changed"
    item = SkillReviewItem(
        skill_id=comp.skill_id,
        status=status,
        base_root=str(previous),
        head_root=str(candidate),
        comparison=comp,
        instruction_changes=inst_changes,
    )
    return ReviewSummary(
        mode="local_diff",
        base_ref=str(previous),
        head_ref=str(candidate),
        base_commit=None,
        head_commit=None,
        items=(item,),
        coverage_notes=comp.coverage_notes,
        analysis_complete=comp.analysis_complete,
    )


def review_git_repo(
    repo: Path,
    *,
    base: str,
    head: str = "HEAD",
    use_merge_base: bool = True,
    working_tree: bool = False,
    run_static: bool = True,
    extra_rules: Sequence[Path] = (),
    semgrep_path: Path | None = None,
    static_timeout: float = 60.0,
    load_approvals: bool = False,
) -> ReviewSummary:
    """Compare all committed skills between base and head revisions without executing repo code."""
    root = Path(repo).resolve()
    _verify_git_repo(root)

    resolved_base_input = _rev_parse(root, base)
    if working_tree:
        resolved_head: str | None = None
        base_commit = resolved_base_input
        mode: ReviewMode = "working_tree"
        head_label = "WORKING_TREE"
    else:
        resolved_head = _rev_parse(root, head)
        head_label = head
        if use_merge_base:
            base_commit = _merge_base(root, resolved_base_input, resolved_head)
            mode = "merge_base"
        else:
            base_commit = resolved_base_input
            mode = "explicit"

    base_skills = _discover_tree_skills(root, base_commit)
    if working_tree:
        head_skills = _discover_working_tree_skills(root)
    else:
        assert resolved_head is not None
        head_skills = _discover_tree_skills(root, resolved_head)

    unsupported = _detect_unsupported_changes(root, base_commit, resolved_head, working_tree)

    base_snaps = {
        rel: _snapshot_from_git_tree(root, base_commit, rel) for rel in sorted(base_skills)
    }
    if working_tree:
        head_snaps = {
            rel: snapshot_from_directory(root / rel, root_label=rel)
            for rel in sorted(head_skills)
        }
    else:
        assert resolved_head is not None
        head_snaps = {
            rel: _snapshot_from_git_tree(root, resolved_head, rel)
            for rel in sorted(head_skills)
        }

    # Detect renames when a removed skill and an added skill share the same skill_id or content hash
    common_roots = sorted(set(base_snaps) & set(head_snaps))
    only_base = sorted(set(base_snaps) - set(head_snaps))
    only_head = sorted(set(head_snaps) - set(base_snaps))
    renamed_pairs: list[tuple[str, str]] = []
    matched_base: set[str] = set()
    matched_head: set[str] = set()

    for b_root in only_base:
        b_snap = base_snaps[b_root]
        for h_root in only_head:
            if h_root in matched_head:
                continue
            h_snap = head_snaps[h_root]
            same_hash = (
                b_snap.content_sha256 is not None
                and b_snap.content_sha256 == h_snap.content_sha256
            )
            same_id = b_snap.skill_id == h_snap.skill_id
            if same_hash or same_id:
                renamed_pairs.append((b_root, h_root))
                matched_base.add(b_root)
                matched_head.add(h_root)
                break

    items: list[SkillReviewItem] = []
    coverage_notes: list[str] = []
    complete = True

    def _analyze(snap: PackageSnapshot) -> AnalyzedSnapshot:
        return analyze_snapshot(
            snap,
            run_static=run_static,
            extra_rules=extra_rules,
            semgrep_path=semgrep_path,
            static_timeout=static_timeout,
            load_approvals=load_approvals,
        )

    for rel in common_roots:
        b_snap = base_snaps[rel]
        h_snap = head_snaps[rel]
        if (
            b_snap.content_sha256 is not None
            and b_snap.content_sha256 == h_snap.content_sha256
            and not b_snap.intake_findings
            and not h_snap.intake_findings
        ):
            items.append(
                SkillReviewItem(
                    skill_id=h_snap.skill_id,
                    status="unchanged",
                    base_root=rel,
                    head_root=rel,
                )
            )
            continue
        before = _analyze(b_snap)
        after = _analyze(h_snap)
        comp = compare_packages(before, after)
        inst_changes = compare_instructions(
            extract_instructions(b_snap),
            extract_instructions(h_snap),
        )
        if not comp.analysis_complete:
            complete = False
        coverage_notes.extend(comp.coverage_notes)
        items.append(
            SkillReviewItem(
                skill_id=comp.skill_id,
                status="unchanged" if comp.unchanged else "changed",
                base_root=rel,
                head_root=rel,
                comparison=comp,
                instruction_changes=inst_changes,
            )
        )

    for b_root, h_root in renamed_pairs:
        b_snap = base_snaps[b_root]
        h_snap = head_snaps[h_root]
        before = _analyze(b_snap)
        after = _analyze(h_snap)
        comp = compare_packages(before, after)
        inst_changes = compare_instructions(
            extract_instructions(b_snap),
            extract_instructions(h_snap),
        )
        if not comp.analysis_complete:
            complete = False
        coverage_notes.extend(comp.coverage_notes)
        items.append(
            SkillReviewItem(
                skill_id=comp.skill_id,
                status="renamed",
                base_root=b_root,
                head_root=h_root,
                comparison=comp,
                instruction_changes=inst_changes,
            )
        )

    for h_root in only_head:
        if h_root in matched_head:
            continue
        after = _analyze(head_snaps[h_root])
        if after.snapshot.content_sha256 is None or any(
            s.requested and s.status not in {"ok", "complete"} for s in after.stage_results
        ):
            complete = False
        items.append(
            SkillReviewItem(
                skill_id=after.snapshot.skill_id,
                status="added",
                base_root=None,
                head_root=h_root,
                added_snapshot=after,
            )
        )

    for b_root in only_base:
        if b_root in matched_base:
            continue
        before = _analyze(base_snaps[b_root])
        items.append(
            SkillReviewItem(
                skill_id=before.snapshot.skill_id,
                status="removed",
                base_root=b_root,
                head_root=None,
                removed_snapshot=before,
            )
        )

    if unsupported:
        coverage_notes.extend(unsupported)

    return ReviewSummary(
        mode=mode,
        base_ref=base,
        head_ref=head_label,
        base_commit=base_commit,
        head_commit=resolved_head,
        items=tuple(items),
        unsupported_changes=tuple(unsupported),
        coverage_notes=tuple(dict.fromkeys(coverage_notes)),
        analysis_complete=complete,
    )


def _git(repo: Path, args: Sequence[str], *, binary: bool = False) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(
        ["git", "-c", "core.fsmonitor=false", *args],
        cwd=repo,
        capture_output=True,
        check=False,
        timeout=30,
    )


def _verify_git_repo(repo: Path) -> None:
    res = _git(repo, ["rev-parse", "--is-inside-work-tree"])
    if res.returncode != 0 or res.stdout.strip() != b"true":
        raise GitReviewError(f"not a git repository: {repo}")


def _rev_parse(repo: Path, rev: str) -> str:
    res = _git(repo, ["rev-parse", "--verify", f"{rev}^{{commit}}"])
    if res.returncode != 0:
        raise GitReviewError(f"revision not found or unavailable: {rev}")
    return res.stdout.decode("utf-8", errors="replace").strip()


def _merge_base(repo: Path, base: str, head: str) -> str:
    res = _git(repo, ["merge-base", base, head])
    if res.returncode != 0 or not res.stdout.strip():
        raise GitReviewError(
            f"merge-base unavailable between {base[:12]} and {head[:12]} "
            "(repository may be a shallow clone; fetch full history or pass --explicit-base)"
        )
    return res.stdout.decode("utf-8", errors="replace").strip()


def _discover_tree_skills(repo: Path, commit: str) -> list[str]:
    res = _git(repo, ["ls-tree", "-r", "-z", "--name-only", commit])
    if res.returncode != 0:
        raise GitReviewError(f"failed to list tree for {commit[:12]}")
    roots: set[str] = set()
    for raw in res.stdout.split(b"\0"):
        if not raw:
            continue
        path = raw.decode("utf-8", errors="surrogateescape")
        posix = PurePosixPath(path)
        if posix.name == "SKILL.md":
            parent = posix.parent.as_posix()
            roots.add("" if parent == "." else parent)
    return sorted(roots)


def _discover_working_tree_skills(repo: Path) -> list[str]:
    roots: set[str] = set()
    for path in repo.rglob("SKILL.md"):
        if ".git" in path.parts:
            continue
        if path.is_file():
            rel = path.parent.relative_to(repo).as_posix()
            roots.add("" if rel == "." else rel)
    return sorted(roots)


def _snapshot_from_git_tree(repo: Path, commit: str, skill_root: str) -> PackageSnapshot:
    args = ["ls-tree", "-r", "-z", commit]
    if skill_root:
        args.extend(["--", skill_root])
    res = _git(repo, args)
    if res.returncode != 0:
        raise GitReviewError(f"failed to inspect tree {commit[:12]}:{skill_root}")

    entries: list[tuple[str, bytes, bool]] = []
    findings: list[Finding] = []
    limitations: list[str] = []

    for record in res.stdout.split(b"\0"):
        if not record:
            continue
        meta, sep, raw_path = record.partition(b"\t")
        if not sep:
            continue
        parts = meta.decode("ascii", errors="replace").split()
        if len(parts) < 3:
            continue
        mode, obj_type, oid = parts[0], parts[1], parts[2]
        full_path = raw_path.decode("utf-8", errors="surrogateescape")
        if skill_root:
            prefix = skill_root + "/"
            if not full_path.startswith(prefix):
                continue
            relpath = full_path[len(prefix) :]
        else:
            relpath = full_path

        if mode == "120000":
            findings.append(Finding(Source.INTAKE, "symlink", Severity.ERROR, file=relpath))
            limitations.append(f"internal symlink rejected in git tree: {relpath}")
            continue
        if mode == "160000" or obj_type == "commit":
            findings.append(Finding(Source.INTAKE, "unreadable", Severity.ERROR, file=relpath))
            limitations.append(f"git submodule cannot be reviewed from local bytes: {relpath}")
            continue
        if obj_type != "blob":
            continue
        blob = _git(repo, ["cat-file", "blob", oid])
        if blob.returncode != 0:
            findings.append(Finding(Source.INTAKE, "unreadable", Severity.ERROR, file=relpath))
            limitations.append(f"could not read git blob {oid[:12]} for {relpath}")
            continue
        entries.append((relpath, blob.stdout, mode == "100755"))

    skill_id = PurePosixPath(skill_root).name if skill_root else repo.name
    return snapshot_from_entries(
        entries,
        skill_id=skill_id,
        root=skill_root or ".",
        revision=commit,
        intake_findings=findings,
        limitations=limitations,
    )


def _detect_unsupported_changes(
    repo: Path,
    base_commit: str,
    head_commit: str | None,
    working_tree: bool,
) -> list[str]:
    args = ["diff", "--raw", "-z", base_commit]
    if not working_tree and head_commit is not None:
        args.append(head_commit)
    res = _git(repo, args)
    if res.returncode != 0:
        return []
    notes: list[str] = []
    tokens = res.stdout.split(b"\0")
    idx = 0
    while idx < len(tokens):
        header = tokens[idx]
        idx += 1
        if not header or not header.startswith(b":"):
            continue
        if idx >= len(tokens):
            break
        path = tokens[idx].decode("utf-8", errors="replace")
        idx += 1
        parts = header[1:].decode("ascii", errors="replace").split()
        if len(parts) >= 2 and ("160000" in (parts[0], parts[1])):
            notes.append(f"Submodule revision changed (cannot review without local bytes): {path}")
        if PurePosixPath(path).name in _LOCKFILE_NAMES:
            notes.append(
                f"External skills lockfile changed ({path}); remote skill bytes are not locally reviewable"
            )
    return notes
