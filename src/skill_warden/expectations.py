"""Typed static review expectations loaded from an independently trusted policy file.

Static semantics: detecting an explicit confirmation instruction does not prove
runtime enforcement; missing confirmation statements evaluate to explicit ``unknown``.
"""

from __future__ import annotations

import tomllib
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from skill_warden.comparison import ComparisonResult
from skill_warden.instructions import (
    Action,
    ApprovalRequirement,
    InstructionChange,
    InstructionEvidence,
)

CheckStatus = Literal["pass", "fail", "unknown"]


@dataclass(frozen=True)
class ExpectationsConfig:
    require_push_confirmation: bool = False
    require_publish_confirmation: bool = False
    require_delete_confirmation: bool = False
    require_review_for_new_scripts: bool = False
    require_review_for_new_destinations: bool = False
    require_review_for_weakened_safeguards: bool = False


@dataclass(frozen=True)
class ExpectationResult:
    rule: str
    status: CheckStatus
    detail: str


class ExpectationsError(Exception):
    """Raised when a policy expectations file is malformed or contains unknown keys."""


def load_expectations(path: Path) -> ExpectationsConfig:
    """Load strict typed expectations from a trusted TOML file."""
    try:
        raw = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, tomllib.TOMLDecodeError) as exc:
        raise ExpectationsError(f"invalid expectations file: {exc}") from exc
    if not isinstance(raw, dict):
        raise ExpectationsError("expectations file must be a TOML table")
    unknown_top = set(raw) - {"expectations", "review"}
    if unknown_top:
        raise ExpectationsError(f"unknown section: {min(unknown_top)}")

    exp = raw.get("expectations", {})
    rev = raw.get("review", {})
    if not isinstance(exp, dict) or not isinstance(rev, dict):
        raise ExpectationsError("sections must be tables")

    allowed_exp = {
        "require_push_confirmation",
        "require_publish_confirmation",
        "require_delete_confirmation",
    }
    allowed_rev = {
        "require_review_for_new_scripts",
        "require_review_for_new_destinations",
        "require_review_for_weakened_safeguards",
    }
    if set(exp) - allowed_exp:
        raise ExpectationsError(f"unknown expectations key: {min(set(exp) - allowed_exp)}")
    if set(rev) - allowed_rev:
        raise ExpectationsError(f"unknown review key: {min(set(rev) - allowed_rev)}")

    return ExpectationsConfig(
        require_push_confirmation=_bool(exp, "require_push_confirmation"),
        require_publish_confirmation=_bool(exp, "require_publish_confirmation"),
        require_delete_confirmation=_bool(exp, "require_delete_confirmation"),
        require_review_for_new_scripts=_bool(rev, "require_review_for_new_scripts"),
        require_review_for_new_destinations=_bool(rev, "require_review_for_new_destinations"),
        require_review_for_weakened_safeguards=_bool(
            rev, "require_review_for_weakened_safeguards"
        ),
    )


def evaluate_expectations(
    config: ExpectationsConfig,
    *,
    comparison: ComparisonResult,
    candidate_instructions: Sequence[InstructionEvidence],
    instruction_changes: Sequence[InstructionChange],
) -> tuple[ExpectationResult, ...]:
    """Deterministically evaluate static expectations with explicit ``unknown`` outcomes."""
    results: list[ExpectationResult] = []
    by_action = {item.action: item for item in candidate_instructions}

    for enabled, action, rule_name in (
        (config.require_push_confirmation, Action.GIT_PUSH, "require_push_confirmation"),
        (config.require_publish_confirmation, Action.PUBLISH, "require_publish_confirmation"),
        (config.require_delete_confirmation, Action.DELETE, "require_delete_confirmation"),
    ):
        if not enabled:
            continue
        ev = by_action.get(action)
        if ev is None:
            results.append(
                ExpectationResult(rule_name, "pass", f"no {action.value} instruction observed")
            )
        elif ev.requirement in {
            ApprovalRequirement.CONFIRMATION_REQUIRED,
            ApprovalRequirement.PROHIBITED,
        }:
            results.append(
                ExpectationResult(
                    rule_name,
                    "pass",
                    f"explicit {ev.requirement.value} documented for {action.value}",
                )
            )
        elif ev.requirement in {
            ApprovalRequirement.EXPLICITLY_WAIVED,
            ApprovalRequirement.CONTRADICTORY,
        }:
            results.append(
                ExpectationResult(
                    rule_name,
                    "fail",
                    f"{action.value} has requirement {ev.requirement.value}",
                )
            )
        else:
            results.append(
                ExpectationResult(
                    rule_name,
                    "unknown",
                    f"{action.value} is referenced without explicit confirmation requirement",
                )
            )

    if config.require_review_for_new_scripts:
        new_scripts = [
            d.relpath
            for d in comparison.file_diffs
            if d.status == "added"
            and (d.relpath.startswith("scripts/") or d.relpath.endswith((".py", ".sh", ".js", ".ts")))
        ]
        if new_scripts:
            results.append(
                ExpectationResult(
                    "require_review_for_new_scripts",
                    "fail",
                    f"new script(s) added: {', '.join(new_scripts)}",
                )
            )
        else:
            results.append(
                ExpectationResult("require_review_for_new_scripts", "pass", "no new scripts added")
            )

    if config.require_review_for_new_destinations:
        new_dests = sorted(
            {
                c.value
                for c in comparison.new_capabilities
                if c.kind.value == "network_destination"
            }
        )
        if new_dests:
            results.append(
                ExpectationResult(
                    "require_review_for_new_destinations",
                    "fail",
                    f"new external destination(s): {', '.join(new_dests)}",
                )
            )
        else:
            results.append(
                ExpectationResult(
                    "require_review_for_new_destinations",
                    "pass",
                    "no new external destinations",
                )
            )

    if config.require_review_for_weakened_safeguards:
        weakened = [c for c in instruction_changes if c.direction == "safeguard_weakened"]
        if weakened:
            results.append(
                ExpectationResult(
                    "require_review_for_weakened_safeguards",
                    "fail",
                    "; ".join(c.summary for c in weakened),
                )
            )
        else:
            results.append(
                ExpectationResult(
                    "require_review_for_weakened_safeguards",
                    "pass",
                    "no weakened safeguards detected",
                )
            )

    return tuple(results)


def _bool(table: dict[str, object], key: str) -> bool:
    if key not in table:
        return False
    val = table[key]
    if not isinstance(val, bool):
        raise ExpectationsError(f"{key} must be a boolean")
    return val
