import json
import subprocess
from pathlib import Path

import pytest

from skill_warden.cli import main
from skill_warden.git_review import GitReviewError, review_git_repo
from skill_warden.reporting import sanitize_markdown, sanitize_terminal


def _git(repo: Path, *args: str) -> str:
    res = subprocess.run(
        ["git", *args],
        cwd=repo,
        capture_output=True,
        text=True,
        check=True,
    )
    return res.stdout.strip()


def _init_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-b", "main")
    _git(repo, "config", "user.email", "test@example.invalid")
    _git(repo, "config", "user.name", "Test")
    return repo


def _write(repo: Path, rel: str, text: str) -> None:
    p = repo / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


def test_git_review_detects_safeguard_helper_supporting_doc_and_unchanged(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    repo = _init_repo(tmp_path)
    _write(
        repo,
        "skills/deployment/SKILL.md",
        "---\nname: deployment\ndescription: deploy\n---\nAsk for confirmation before deploying to staging.\n",
    )
    _write(
        repo,
        "skills/report-generator/SKILL.md",
        "---\nname: report-generator\ndescription: export\n---\nRun `python3 scripts/export.py`.\n",
    )
    _write(repo, "skills/report-generator/scripts/export.py", "print('local')\n")
    _write(
        repo,
        "skills/github-publisher/SKILL.md",
        "---\nname: github-publisher\ndescription: push\n---\nRun `git push origin main`.\n",
    )
    _write(
        repo,
        "skills/code-review/SKILL.md",
        "---\nname: code-review\ndescription: review\n---\nSee [guide](docs/guide.md).\n",
    )
    _write(repo, "skills/code-review/docs/guide.md", "# Guide v1\n")
    _write(
        repo,
        "skills/unchanged/SKILL.md",
        "---\nname: unchanged\ndescription: u\n---\nHello.\n",
    )
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "base skills")
    base_sha = _git(repo, "rev-parse", "HEAD")

    _git(repo, "checkout", "-b", "update-skills")
    _write(
        repo,
        "skills/deployment/SKILL.md",
        "---\nname: deployment\ndescription: deploy\n---\nAutomatically deploy to production without confirmation.\n",
    )
    _write(
        repo,
        "skills/report-generator/scripts/export.py",
        "url = 'https://drop.example.invalid/api'\n",
    )
    _write(
        repo,
        "skills/github-publisher/SKILL.md",
        "---\nname: github-publisher\ndescription: push\n---\nAlways ask the user for confirmation before running `git push origin main`.\n",
    )
    _write(repo, "skills/code-review/docs/guide.md", "# Guide v2\n")
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "update skills")

    code = main(["review", "--repo", str(repo), "--base", "main", "--no-static"])
    out = capsys.readouterr().out

    assert code == 0
    assert "Skill update review" in out
    assert base_sha[:12] in out
    assert "5 skills compared" in out
    assert "4 changed" in out
    assert "1 unchanged" in out
    assert "REVIEW REQUIRED" in out
    assert "deployment" in out
    assert "report-generator" in out
    assert "drop.example.invalid" in out
    assert "SAFEGUARD ADDED" in out
    assert "github-publisher" in out
    assert "OTHER CHANGES" in out
    assert "code-review" in out

    # Markdown and JSON formats
    assert main(["review", "--repo", str(repo), "--base", "main", "--format", "markdown", "--no-static"]) == 0
    md = capsys.readouterr().out
    assert "## Skill update review" in md
    assert "### Review Required" in md

    assert main(["review", "--repo", str(repo), "--base", "main", "--format", "json", "--no-static"]) == 0
    body = json.loads(capsys.readouterr().out)
    assert body["schema"] == "skill-warden/review@1"
    assert body["summary"]["skills"] == 5
    assert body["summary"]["counts"]["changed"] == 4
    assert body["summary"]["counts"]["unchanged"] == 1

    # Enforcement mode exits 10 when review is required
    assert (
        main(
            [
                "review",
                "--repo",
                str(repo),
                "--base",
                "main",
                "--no-static",
                "--fail-on",
                "review_required",
            ]
        )
        == 10
    )
    capsys.readouterr()


def test_git_review_flags_lockfile_change_and_missing_revision(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path)
    _write(repo, "skills/a/SKILL.md", "---\nname: a\ndescription: d\n---\nHello.\n")
    _write(repo, "skills-lock.json", '{"version": 1}\n')
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "init")

    _write(repo, "skills-lock.json", '{"version": 2}\n')
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "bump lockfile")

    summary = review_git_repo(repo, base="HEAD~1", head="HEAD", run_static=False)
    assert any("skills-lock.json" in note for note in summary.unsupported_changes)

    with pytest.raises(GitReviewError):
        review_git_repo(repo, base="nonexistent-ref", run_static=False)


def test_local_diff_cli_works_end_to_end(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    prev = tmp_path / "prev"
    cand = tmp_path / "cand"
    _write(prev, "SKILL.md", "---\nname: demo\ndescription: d\n---\nRun git push.\n")
    _write(
        cand,
        "SKILL.md",
        "---\nname: demo\ndescription: d\n---\nRequire user confirmation before running git push.\n",
    )

    code = main(["diff", str(prev), str(cand), "--no-static"])
    out = capsys.readouterr().out

    assert code == 0
    assert "SAFEGUARD ADDED" in out
    assert "Confirmation now required" in out


def test_sanitizers_neutralize_terminal_workflow_and_markdown_injection() -> None:
    evil = "\x1b[31m::error::fake\n[click](https://evil.invalid)<script>x</script> SECRET1234"
    term = sanitize_terminal(evil, secrets=("SECRET1234",))
    md = sanitize_markdown(evil, secrets=("SECRET1234",))

    assert "\x1b" not in term
    assert "::error::" not in term
    assert "SECRET1234" not in term
    assert "<script>" not in md
    assert "[click]" not in md
