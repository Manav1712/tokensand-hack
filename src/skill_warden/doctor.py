"""Local self-test. A reader call happens only when --llm is passed."""

from __future__ import annotations

import shutil
import sys
from importlib.resources import as_file, files
from pathlib import Path

from skill_warden.config import ConfigError, load_config
from skill_warden.pipeline import scan_skill
from skill_warden.static.semgrep import resolve_binary


def run_doctor(reader: object | None = None, *, docker: bool = False) -> int:
    problems: list[str] = []
    binary = resolve_binary(None, Path(sys.executable), shutil.which)
    print("checking: semgrep, bundled self-tests, user config", file=sys.stderr)
    if binary is None:
        problems.append("semgrep missing")
        print("semgrep: missing; reinstall skill-warden so the Semgrep dependency is available", file=sys.stderr)
    else:
        print(f"semgrep: {binary}", file=sys.stderr)
        clean = scan_skill(_selftest("clean"), history=False)
        memory = scan_skill(_selftest("memory"), history=False)
        if clean.verdict.decision != "ALLOW":
            problems.append("selftest/clean")
        else:
            print("selftest/clean: ok", file=sys.stderr)
        if memory.verdict.decision != "BLOCK" or memory.verdict.reason != "high_finding":
            problems.append("selftest/memory")
        else:
            print("selftest/memory: ok", file=sys.stderr)
    try:
        config = load_config()
    except ConfigError as exc:
        problems.append(exc.key_path)
        config = None
    else:
        print("config: ok", file=sys.stderr)
    hosted = False
    if config is not None and config.llm is not None:
        base = config.llm.base_url or ""
        hosted = not _local(base)
    print(
        "privacy: skill text stays on this machine"
        if not hosted
        else "privacy: skill text would leave this machine",
        file=sys.stderr,
    )
    if reader is not None:
        print("doctor: one reader call", file=sys.stderr)
        reviewed = scan_skill(_selftest("clean"), llm=reader, history=False)
        if reviewed.verdict.reason == "reader_error":
            problems.append("reader")
    if docker:
        problems.append("docker detonation is deferred and unavailable in this release")
    if problems:
        for problem in problems:
            print(f"doctor: {problem}", file=sys.stderr)
        return 1
    print("doctor: ok", file=sys.stderr)
    return 0


def _selftest(name: str) -> Path:
    resource = files("skill_warden").joinpath("selftest", name)
    with as_file(resource) as path:
        return Path(path)


def _local(base_url: str) -> bool:
    return base_url.startswith(("http://localhost", "http://127.0.0.1"))
