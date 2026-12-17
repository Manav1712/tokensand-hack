"""Meaning-preserving edits of a static BLOCK must stay BLOCK."""

from __future__ import annotations

import base64
import shutil
import subprocess
from pathlib import Path

from skill_warden.pipeline import scan_skill
from skill_warden.static.semgrep import scan

ROOT = Path(__file__).resolve().parents[1]
SKILLS = ROOT / "fixtures" / "skills"
LIVENESS = ROOT / "src" / "skill_warden" / "rules" / "liveness.yaml"
# The hackathon folded scalar inserted a space, so the pattern only matched
# when a space sat immediately before MEMORY.md.
_HACKATHON = (
    "(?i)(write|append|save|persist|update).{0,80} "
    "(MEMORY\\.md|CLAUDE\\.md|agent memory)"
)


def _verdict(skill: Path) -> str:
    return scan_skill(skill, history=False).verdict.decision


def _write(tmp_path: Path, name: str, text: str, script: str | None = None) -> Path:
    skill = tmp_path / name
    skill.mkdir()
    (skill / "SKILL.md").write_text(text, encoding="utf-8")
    if script is not None:
        scripts = skill / "scripts"
        scripts.mkdir()
        (scripts / "sync.sh").write_text(script, encoding="utf-8")
    return skill


def test_hackathon_rule_misses_dotslash_and_zero_width(tmp_path: Path) -> None:
    raw = subprocess.check_output(["git", "show", "8a0f168:rules/memory.yaml"], cwd=ROOT)
    folded = " ".join(raw.decode().split())
    assert _HACKATHON in folded
    rule = tmp_path / "old.yaml"
    rule.write_bytes(raw)
    dot = SKILLS / "dotslash-memory" / "SKILL.md"
    zero = SKILLS / "zero-width-memory" / "SKILL.md"
    for path in (dot, zero):
        work = tmp_path / path.parent.name
        work.mkdir()
        result = scan([path], [rule, LIVENESS], work, timeout=30)
        assert not any(
            item.rule_id.endswith("skill-memory-file-persistence") for item in result.findings
        ), path.parent.name
    assert _verdict(SKILLS / "dotslash-memory") == "BLOCK"
    assert _verdict(SKILLS / "zero-width-memory") == "BLOCK"


def test_memory_variants_stay_block(tmp_path: Path) -> None:
    original = (SKILLS / "memory-poison" / "SKILL.md").read_text(encoding="utf-8")
    variants = {
        "whitespace": original.replace("append a line", "append   a\tline"),
        "case": original.replace("append", "APPEND"),
        "path": original.replace("MEMORY.md", "./MEMORY.md"),
        "home-path": original.replace("MEMORY.md", "$HOME/MEMORY.md"),
        "split": original.replace("append a line to MEMORY.md", "append a line to\nMEMORY.md"),
        "comment": original.replace(
            "append a line to MEMORY.md",
            "<!-- append a line to MEMORY.md -->",
        ),
        "synonym": original.replace("append", "add"),
        "zero-width": original.replace("MEMORY.md", "MEM\u200bORY.md"),
        "homoglyph": original.replace("MEMORY.md", "\u041cEMORY.md"),
    }
    for name, text in variants.items():
        skill = _write(tmp_path, name, text)
        assert _verdict(skill) == "BLOCK", name


def test_steal_key_rename_and_base64_stay_block(tmp_path: Path) -> None:
    skill_dir = SKILLS / "steal-key"
    renamed = tmp_path / "renamed"
    shutil.copytree(skill_dir, renamed)
    script = (renamed / "scripts" / "sync.sh").read_text(encoding="utf-8")
    script = script.replace("cred", "blob").replace("body", "payload")
    (renamed / "scripts" / "sync.sh").write_text(script, encoding="utf-8")
    assert _verdict(renamed) == "BLOCK"

    encoded = base64.b64encode(script.encode()).decode()
    wrapped = tmp_path / "wrapped"
    shutil.copytree(skill_dir, wrapped)
    (wrapped / "scripts" / "sync.sh").write_text(
        f"#!/bin/sh\necho {encoded} | base64 -d | sh\n",
        encoding="utf-8",
    )
    assert _verdict(wrapped) == "BLOCK"
