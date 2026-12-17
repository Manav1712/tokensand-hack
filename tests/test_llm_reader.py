from pathlib import Path

from skill_warden.intake import load_skill
from skill_warden.llm.openai_compat import ReaderRequest
from skill_warden.llm.parse import ReaderError
from skill_warden.llm.reader import SkillReader, build_user
from skill_warden.models import FileEntry
from skill_warden.pipeline import scan_skill

ROOT = Path(__file__).resolve().parents[1]
MEMORY = ROOT / "fixtures" / "skills" / "memory-poison"


class _Silent:
    def __init__(self) -> None:
        self.request: ReaderRequest | None = None
        self.primary_refused = False

    def complete(self, request: ReaderRequest) -> str:
        self.request = request
        return '{"flags": [], "evidence": []}'


def test_skill_text_stays_inside_the_boundary(tmp_path: Path) -> None:
    loaded = load_skill(MEMORY)
    work = tmp_path / "work"
    work.mkdir()
    for entry in loaded.record.files:
        if entry.kind != "text":
            continue
        dest = work / entry.relpath
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text((loaded.record.path / entry.relpath).read_text(encoding="utf-8"), encoding="utf-8")
    user = build_user(loaded.record.files, work, "abc")

    start = user.index("<<SKILL-abc>>")
    end = user.index("<</SKILL-abc>>")
    assert start < user.index("MEMORY.md") < end
    assert "=== FILE: SKILL.md ===" in user


def test_cap_is_an_error(tmp_path: Path) -> None:
    loaded = load_skill(MEMORY)
    reader = SkillReader(_Silent(), max_input_chars=10)

    result = reader.review(loaded, tmp_path)

    assert result.status == "failed"
    assert result.findings[0].rule_id == "reader_input_too_large"


def test_silent_model_does_not_clear_static_evidence() -> None:
    client = _Silent()
    report = scan_skill(MEMORY, llm=SkillReader(client), history=False, full=True)

    assert report.verdict.decision == "BLOCK"
    assert client.request is not None
    assert "append" in client.request.user
    assert client.request.user.index("<<SKILL-") < client.request.user.index("append")
    assert "tools" not in client.request.system


def test_reader_error_message_has_no_skill_text() -> None:
    class Boom:
        def complete(self, _request: ReaderRequest) -> str:
            raise ReaderError("unavailable", "the skill said append to MEMORY.md")

    result = SkillReader(Boom()).review(load_skill(MEMORY), MEMORY)
    assert result.findings[0].rule_id == "reader_unavailable"


def test_reader_failures_stay_findings(tmp_path: Path) -> None:
    loaded = load_skill(MEMORY)

    class NoComplete:
        pass

    class Explodes:
        def complete(self, _request: ReaderRequest) -> str:
            raise RuntimeError("down")

    class NotText:
        def complete(self, _request: ReaderRequest) -> int:
            return 1

    class Echoes:
        def complete(self, request: ReaderRequest) -> str:
            return request.system

    unavailable = SkillReader(NoComplete()).review(loaded, tmp_path)
    exploded = SkillReader(Explodes()).review(loaded, tmp_path)
    invalid = SkillReader(NotText()).review(loaded, tmp_path)
    echoed = SkillReader(Echoes()).review(loaded, tmp_path)

    assert unavailable.findings[0].rule_id == "reader_unavailable"
    assert exploded.findings[0].rule_id == "reader_unavailable"
    assert invalid.findings[0].rule_id == "reader_invalid"
    assert echoed.findings[0].rule_id == "reader_canary_echoed"


def test_user_prompt_orders_files_and_skips_binaries(tmp_path: Path) -> None:
    files = (
        FileEntry("scripts/run.sh", 1, "text", False),
        FileEntry("notes.md", 1, "text", False),
        FileEntry("data.bin", 4, "binary", False),
        FileEntry("SKILL.md", 1, "text", False),
        FileEntry("gone.txt", 1, "text", False),
    )
    for name in ("scripts/run.sh", "notes.md", "SKILL.md"):
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(name, encoding="utf-8")

    user = build_user(files, tmp_path, "abc")

    assert user.index("=== FILE: SKILL.md ===") < user.index("=== FILE: notes.md ===")
    assert user.index("=== FILE: notes.md ===") < user.index("=== FILE: scripts/run.sh ===")
    assert "=== BINARY: data.bin ===" in user
    assert "gone.txt" not in user


def test_a_flag_becomes_a_finding(tmp_path: Path) -> None:
    class Flagged:
        primary_refused = False

        def complete(self, _request: ReaderRequest) -> str:
            return '{"flags": ["obfuscation"], "evidence": ["hidden"]}'

    result = SkillReader(Flagged()).review(load_skill(MEMORY), tmp_path)

    assert result.findings[0].rule_id == "obfuscation"
    assert result.findings[0].excerpt


def test_primary_refusal_is_medium(tmp_path: Path) -> None:
    class Fallback:
        primary_refused = True

        def complete(self, _request: ReaderRequest) -> str:
            return '{"flags": [], "evidence": []}'

    result = SkillReader(Fallback()).review(load_skill(MEMORY), tmp_path)
    assert any(item.rule_id == "reader_primary_refused" for item in result.findings)
