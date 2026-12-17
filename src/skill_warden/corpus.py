"""Static measurements over a directory of skills."""

from __future__ import annotations

from collections import Counter
from pathlib import Path

from skill_warden.pipeline import scan_skill


def skill_dirs(corpus: Path) -> list[Path]:
    """Skill directories, one per SKILL.md."""
    found = [path.parent for path in corpus.rglob("SKILL.md") if path.is_file()]
    return sorted(found, key=lambda path: path.as_posix())


def measure_static(corpus: Path) -> dict[str, object]:
    """Count verdicts and Semgrep rule hits. History is not written."""
    block = ask = allow = 0
    rules: Counter[str] = Counter()
    for skill in skill_dirs(corpus):
        report = scan_skill(skill, history=False)
        decision = report.verdict.decision
        if decision == "BLOCK":
            block += 1
        elif decision == "ASK":
            ask += 1
        else:
            allow += 1
        for finding in report.findings:
            if finding.source.value == "semgrep" and not finding.rule_id.endswith(".ok"):
                rules[finding.rule_id.split(".")[-1]] += 1
    return {
        "skills": block + ask + allow,
        "block": block,
        "ask": ask,
        "allow": allow,
        "rules": dict(sorted(rules.items())),
    }
