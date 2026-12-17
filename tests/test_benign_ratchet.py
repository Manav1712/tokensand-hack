"""BLOCK and ASK counts on the benign corpus may fall, not rise."""

import json
from pathlib import Path

from skill_warden.corpus import measure_static as measure

ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / "fixtures" / "benign"
BASELINE = ROOT / "eval" / "baseline.json"


def test_licenses_cover_every_skill_directory() -> None:
    text = (CORPUS / "LICENSES").read_text(encoding="utf-8")
    for skill in CORPUS.rglob("SKILL.md"):
        assert skill.parent.name in text, skill.parent


def test_corpus_matches_the_baseline() -> None:
    recorded = json.loads(BASELINE.read_text(encoding="utf-8"))
    assert isinstance(recorded.get("reason"), str) and recorded["reason"].strip()
    current = measure(CORPUS)
    assert current["skills"] == recorded["skills"]
    assert int(current["block"]) <= int(recorded["block"])
    assert int(current["ask"]) <= int(recorded["ask"])
    recorded_rules = recorded["rules"]
    rules = current["rules"]
    assert isinstance(rules, dict)
    for rule_id, count in rules.items():
        previous = int(recorded_rules.get(rule_id, 0))
        assert int(count) <= previous, rule_id
