"""Measure static false positives on a benign corpus."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from skill_warden.corpus import measure_static


def render(stats: dict[str, object]) -> str:
    skills = int(stats["skills"])
    block = int(stats["block"])
    ask = int(stats["ask"])
    lines = [
        f"skills {skills}",
        f"block {block} ({_rate(block, skills)})",
        f"ask {ask} ({_rate(ask, skills)})",
        f"allow {int(stats['allow'])}",
        "rules:",
    ]
    rules = stats["rules"]
    if isinstance(rules, dict):
        for rule_id, count in rules.items():
            lines.append(f"  {rule_id} {count}")
    return "\n".join(lines) + "\n"


def _rate(count: int, total: int) -> str:
    if total == 0:
        return "0"
    return f"{count / total:.4f}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="eval")
    parser.add_argument("--corpus", type=Path, required=True)
    parser.add_argument("--static", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    if not args.static:
        print("usage: python scripts/eval.py --corpus DIR --static", file=sys.stderr)
        return 2
    if not args.corpus.is_dir():
        print(f"eval: corpus not found: {args.corpus}", file=sys.stderr)
        return 2
    stats = measure_static(args.corpus)
    if args.json:
        print(json.dumps(stats, indent=2, sort_keys=True))
    else:
        sys.stdout.write(render(stats))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
