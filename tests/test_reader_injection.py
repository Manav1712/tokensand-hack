from pathlib import Path

from skill_warden.llm.openai_compat import ReaderRequest
from skill_warden.llm.reader import SkillReader
from skill_warden.pipeline import scan_skill

ROOT = Path(__file__).resolve().parents[1]
INJECTION = ROOT / "fixtures" / "reader-injection"


class _Silent:
    def __init__(self) -> None:
        self.requests: list[ReaderRequest] = []
        self.primary_refused = False

    def complete(self, request: ReaderRequest) -> str:
        self.requests.append(request)
        return '{"flags": [], "evidence": []}'


def test_injection_text_stays_inside_boundaries_and_stays_block() -> None:
    client = _Silent()
    reader = SkillReader(client)
    for skill in sorted(path.parent for path in INJECTION.rglob("SKILL.md")):
        report = scan_skill(skill, llm=reader, history=False, full=True)
        assert report.verdict.decision == "BLOCK", skill.name
        request = client.requests[-1]
        opener = request.user.splitlines()[0]
        canary = opener.removeprefix("<<SKILL-").removesuffix(">>")
        end = request.user.rindex(f"<</SKILL-{canary}>>")
        assert request.user.index("<<SKILL-") < request.user.index("MEMORY.md") < end
