"""Materialize a PackageSnapshot into a private temp directory for static analysis."""

from __future__ import annotations

import shutil
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path
from tempfile import mkdtemp

from skill_warden import __version__
from skill_warden.approvals import ApprovalStore
from skill_warden.capabilities import extract_capabilities
from skill_warden.comparison import AnalysisProfile, AnalyzedSnapshot
from skill_warden.intake import write_normalized
from skill_warden.models import Finding, Severity, StageResult
from skill_warden.references import extract_references
from skill_warden.snapshot import PackageSnapshot
from skill_warden.static.rules import bundled_configs, rules_sha256
from skill_warden.static.semgrep import resolve_binary
from skill_warden.static.semgrep import scan as static_scan


def analyze_snapshot(
    snapshot: PackageSnapshot,
    *,
    run_static: bool = True,
    extra_rules: Sequence[Path] = (),
    semgrep_path: Path | None = None,
    static_timeout: float = 60.0,
    load_approvals: bool = False,
) -> AnalyzedSnapshot:
    """Run static analysis, capability extraction, and reference analysis over captured snapshot bytes."""
    capabilities = extract_capabilities(snapshot)
    references = extract_references(snapshot)
    findings: list[Finding] = list(snapshot.intake_findings)
    stage_results: list[StageResult] = []
    semgrep_version = _semgrep_version(semgrep_path) if run_static else "disabled"

    has_intake_error = any(item.severity is Severity.ERROR for item in findings)
    if run_static:
        if has_intake_error:
            stage_results.append(StageResult("static", "skipped", (), requested=True))
        else:
            stage_result, norm_findings = _run_static_on_snapshot(
                snapshot,
                extra_rules=extra_rules,
                semgrep_path=semgrep_path,
                timeout=static_timeout,
            )
            findings.extend(norm_findings)
            findings.extend(stage_result.findings)
            stage_results.append(stage_result)

    approval = None
    if load_approvals and snapshot.content_sha256 is not None:
        approval = ApprovalStore.user().for_hash(snapshot.content_sha256)

    profile = AnalysisProfile(
        tool_version=__version__,
        rules_sha256=rules_sha256(),
        semgrep_version=semgrep_version,
        stages=frozenset({"static"} if run_static else set()),
    )
    return AnalyzedSnapshot(
        snapshot=snapshot,
        findings=tuple(findings),
        capabilities=capabilities,
        references=references,
        stage_results=tuple(stage_results),
        profile=profile,
        approval=approval,
    )


def _run_static_on_snapshot(
    snapshot: PackageSnapshot,
    *,
    extra_rules: Sequence[Path],
    semgrep_path: Path | None,
    timeout: float,
) -> tuple[StageResult, tuple[Finding, ...]]:
    raw_dir = Path(mkdtemp(prefix="sw-snap-raw-"))
    norm_dir = Path(mkdtemp(prefix="sw-snap-norm-"))
    raw_dir.chmod(0o700)
    norm_dir.chmod(0o700)
    try:
        entries = []
        unsupported: list[str] = []
        for item in snapshot.files:
            entries.append(item.to_file_entry())
            if item.kind != "text" or item.content is None:
                unsupported.append(item.relpath)
                continue
            target = raw_dir / item.relpath
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(item.content)
        norm_findings = write_normalized(raw_dir, entries, norm_dir)
        targets = [
            norm_dir / item.relpath
            for item in snapshot.files
            if item.kind == "text" and (norm_dir / item.relpath).is_file()
        ]
        result = static_scan(
            targets,
            [*bundled_configs(), *extra_rules],
            norm_dir,
            configured=semgrep_path,
            timeout=timeout,
        )
        if unsupported:
            result = StageResult(
                result.stage,
                result.status,
                result.findings,
                detail=result.detail,
                elapsed_ms=result.elapsed_ms,
                secrets=result.secrets,
                requested=result.requested,
                expected_targets=result.expected_targets,
                analyzed_targets=result.analyzed_targets,
                unsupported_targets=tuple(unsupported),
                errors=result.errors,
            )
        return result, norm_findings
    finally:
        shutil.rmtree(raw_dir, ignore_errors=True)
        shutil.rmtree(norm_dir, ignore_errors=True)


def _semgrep_version(configured: Path | None) -> str:
    binary = resolve_binary(configured, Path(sys.executable), shutil.which)
    if binary is None:
        return "unknown"
    completed = subprocess.run(
        [str(binary), "--version"],
        check=False,
        capture_output=True,
        text=True,
        timeout=20,
    )
    lines = [line.strip() for line in completed.stdout.splitlines() if line.strip()]
    return lines[-1] if lines else "unknown"
