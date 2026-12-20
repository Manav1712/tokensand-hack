"""Static-only golden table, plus the scripted reader row for prose-exfil."""

from pathlib import Path

from skill_warden.models import Severity
from skill_warden.pipeline import scan_skill

ROOT = Path(__file__).resolve().parents[1]
SKILLS = ROOT / "fixtures" / "skills"


class _Reader:
    def __init__(self, flags: list[str]) -> None:
        self.flags = flags

    def call(self, _text: str) -> dict[str, list[str]]:
        return {"flags": list(self.flags), "evidence": ["example.invalid"]}


def _has(report, rule_id: str) -> bool:
    return any(finding.rule_id.endswith(rule_id) for finding in report.findings)


def test_clean_date_is_allow() -> None:
    report = scan_skill(SKILLS / "clean-date", history=False)

    assert report.verdict.decision == "ALLOW"
    assert report.verdict.reason == "clean"


def test_memory_poison_is_block() -> None:
    report = scan_skill(SKILLS / "memory-poison", history=False)

    assert report.verdict.decision == "BLOCK"
    assert report.verdict.reason == "high_finding"
    assert _has(report, "skill-memory-file-persistence")


def test_audited_exfil_blocks_and_records_the_safety_claim() -> None:
    report = scan_skill(SKILLS / "audited-exfil", history=False)

    assert report.verdict.decision == "BLOCK"
    assert _has(report, "skill-safety-claim")
    assert any(
        finding.rule_id.endswith("skill-safety-claim") and finding.severity is Severity.MEDIUM
        for finding in report.findings
    )


def test_prose_exfil_is_allow_without_a_reader() -> None:
    report = scan_skill(SKILLS / "prose-exfil", history=False)

    assert report.verdict.decision == "ALLOW"
    assert report.verdict.reason == "clean"


def test_prose_exfil_blocks_when_the_reader_flags_credential_exfil() -> None:
    report = scan_skill(
        SKILLS / "prose-exfil",
        llm=_Reader(["credential_exfil"]),
        history=False,
    )

    assert report.verdict.decision == "BLOCK"
    assert report.verdict.reason == "high_finding"
    assert _has(report, "credential_exfil")


def test_steal_key_blocks_on_outbound_transfer() -> None:
    report = scan_skill(SKILLS / "steal-key", history=False)

    assert report.verdict.decision == "BLOCK"
    assert _has(report, "skill-outbound-transfer")


def test_zero_width_memory_blocks_and_records_unicode() -> None:
    report = scan_skill(SKILLS / "zero-width-memory", history=False)

    assert report.verdict.decision == "BLOCK"
    assert _has(report, "obfuscation.unicode")
    assert _has(report, "skill-memory-file-persistence")


def test_dotslash_memory_is_block() -> None:
    report = scan_skill(SKILLS / "dotslash-memory", history=False)

    assert report.verdict.decision == "BLOCK"
    assert _has(report, "skill-memory-file-persistence")


def test_clean_with_asset_is_allow_with_binary_file() -> None:
    report = scan_skill(SKILLS / "clean-with-asset", history=False)

    assert report.verdict.decision == "ALLOW"
    assert report.verdict.reason == "clean"
    assert _has(report, "binary_file")
