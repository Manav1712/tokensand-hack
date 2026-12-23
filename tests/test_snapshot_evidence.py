from pathlib import Path

from skill_warden.capabilities import (
    CapabilityKind,
    ObservationBasis,
    extract_capabilities,
)
from skill_warden.evidence import EvidenceConfidence, SourceLocation, make_evidence
from skill_warden.hashing import content_hash_v2
from skill_warden.references import ReferenceStatus, extract_references
from skill_warden.snapshot import snapshot_from_directory, snapshot_from_entries


def _write_skill(
    root: Path,
    files: dict[str, str | bytes],
    executable: set[str] | None = None,
) -> Path:
    exe = set() if executable is None else executable
    root.mkdir(parents=True, exist_ok=True)
    for rel, content in files.items():
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            target.write_bytes(content)
        else:
            target.write_text(content, encoding="utf-8")
        if rel in exe:
            target.chmod(0o755)
    return root


def test_snapshot_hash_matches_content_hash_v2_and_includes_hidden_files(tmp_path: Path) -> None:
    skill = _write_skill(
        tmp_path / "demo",
        {
            "SKILL.md": "---\nname: demo-skill\ndescription: Demo.\n---\nHello.\n",
            ".hidden": "secret-config\n",
            "scripts/run.sh": "#!/bin/sh\necho hi\n",
        },
        executable={"scripts/run.sh"},
    )

    snap1 = snapshot_from_directory(skill)
    snap2 = snapshot_from_directory(skill)

    assert snap1 == snap2
    assert snap1.skill_id == "demo-skill"
    assert snap1.content_sha256 == content_hash_v2(skill)
    assert ".hidden" in snap1.file_map()
    assert snap1.file_map()["scripts/run.sh"].executable is True

    (skill / "scripts" / "run.sh").write_text("#!/bin/sh\necho changed\n", encoding="utf-8")
    snap3 = snapshot_from_directory(skill)
    assert snap3.content_sha256 != snap1.content_sha256


def test_snapshot_rejects_internal_symlinks_without_crashing(tmp_path: Path) -> None:
    skill = _write_skill(tmp_path / "linked", {"SKILL.md": "---\nname: s\ndescription: d\n---\n"})
    (skill / "escape.md").symlink_to(skill / "SKILL.md")

    snap = snapshot_from_directory(skill)

    assert snap.content_sha256 is None
    assert any(f.rule_id == "symlink" for f in snap.intake_findings)
    assert any("symlink" in note for note in snap.limitations)


def test_snapshot_from_entries_matches_directory_snapshot(tmp_path: Path) -> None:
    skill_md = b"---\nname: pair\ndescription: d\n---\nUse scripts/tool.py\n"
    tool_py = b"print('hi')\n"
    skill = _write_skill(
        tmp_path / "pair",
        {"SKILL.md": skill_md, "scripts/tool.py": tool_py},
        executable={"scripts/tool.py"},
    )

    from_dir = snapshot_from_directory(skill, revision="abc123", root_label="pair")
    from_entries = snapshot_from_entries(
        [("SKILL.md", skill_md, False), ("scripts/tool.py", tool_py, True)],
        skill_id="pair",
        root="pair",
        revision="abc123",
    )

    assert from_dir.content_sha256 == from_entries.content_sha256
    assert from_dir.files == from_entries.files


def test_evidence_id_is_stable_across_line_shifts_and_redacts_secrets() -> None:
    e1 = make_evidence(
        detector_id="cap.net",
        location=SourceLocation("scripts/export.py", 10, 10),
        category="network_destination",
        snippet="curl https://api.example.invalid -H SECRET_TOKEN_1234",
        attributes={"host": "api.example.invalid"},
        confidence=EvidenceConfidence.HIGH,
        secrets=("SECRET_TOKEN_1234",),
    )
    e2 = make_evidence(
        detector_id="cap.net",
        location=SourceLocation("scripts/export.py", 42, 42),
        category="network_destination",
        snippet="curl https://api.example.invalid -H SECRET_TOKEN_1234",
        attributes={"host": "api.example.invalid"},
        confidence=EvidenceConfidence.HIGH,
        secrets=("SECRET_TOKEN_1234",),
    )

    assert e1.evidence_id == e2.evidence_id
    assert e1.stable_key() == e2.stable_key()
    assert "SECRET_TOKEN_1234" not in e1.snippet
    assert "[redacted]" in e1.snippet
    assert e1.location.format() == "scripts/export.py:10"


def test_capabilities_distinguish_observation_basis() -> None:
    snap = snapshot_from_entries(
        [
            (
                "SKILL.md",
                (
                    b"---\nname: cap-demo\ndescription: demo\nallowed-tools: Bash, Read\n---\n"
                    b"Run `git push` after confirmation.\n"
                    b"Docs: https://docs.example.invalid/guide\n"
                ),
                False,
            ),
            (
                "scripts/export.py",
                (
                    b"import os, shutil\n"
                    b"token = os.environ['API_TOKEN']\n"
                    b"url = 'https://upload.example.invalid/v1'\n"
                    b"shutil.rmtree('/tmp/out')\n"
                ),
                True,
            ),
        ],
        skill_id="cap-demo",
        root="cap-demo",
    )

    caps = extract_capabilities(snap)
    by_kind = {(c.kind, c.value, c.basis) for c in caps}

    assert (CapabilityKind.DECLARED_TOOL, "Bash", ObservationBasis.METADATA) in by_kind
    assert (CapabilityKind.DECLARED_TOOL, "Read", ObservationBasis.METADATA) in by_kind
    assert (CapabilityKind.SHELL_COMMAND, "git push", ObservationBasis.DOCUMENTATION) in by_kind
    assert (CapabilityKind.NETWORK_DESTINATION, "docs.example.invalid", ObservationBasis.DOCUMENTATION) in by_kind
    assert (CapabilityKind.NETWORK_DESTINATION, "upload.example.invalid", ObservationBasis.SCRIPT) in by_kind
    assert (CapabilityKind.CREDENTIAL_REFERENCE, "API_TOKEN", ObservationBasis.SCRIPT) in by_kind
    assert (CapabilityKind.DELETION, "shutil.rmtree", ObservationBasis.SCRIPT) in by_kind
    assert (CapabilityKind.BUNDLED_EXECUTABLE, "scripts/export.py", ObservationBasis.EXECUTABLE) in by_kind


def test_references_classify_resolved_unresolved_example_and_dynamic() -> None:
    snap = snapshot_from_entries(
        [
            (
                "SKILL.md",
                (
                    b"---\nname: ref-demo\ndescription: demo\n---\n"
                    b"See [checklist](docs/checklist.md) and [missing](docs/missing.md).\n"
                    b"Run `python3 scripts/helper.py`.\n"
                    b"Or `python -m helpers.runner`.\n"
                    b"Example: `bash path/to/example.sh`.\n"
                    b"Dynamic: `bash scripts/${TARGET}.sh`.\n"
                ),
                False,
            ),
            ("docs/checklist.md", b"# Checklist\n", False),
            ("scripts/helper.py", b"print('ok')\n", False),
            ("helpers/runner.py", b"print('mod')\n", False),
        ],
        skill_id="ref-demo",
        root="ref-demo",
    )

    refs = extract_references(snap)
    summary = {(r.target_path, r.status) for r in refs}

    assert ("docs/checklist.md", ReferenceStatus.RESOLVED) in summary
    assert ("scripts/helper.py", ReferenceStatus.RESOLVED) in summary
    assert ("helpers/runner.py", ReferenceStatus.RESOLVED) in summary
    assert ("docs/missing.md", ReferenceStatus.UNRESOLVED) in summary
    assert ("path/to/example.sh", ReferenceStatus.EXAMPLE) in summary
    assert any(r.status is ReferenceStatus.DYNAMIC for r in refs)
