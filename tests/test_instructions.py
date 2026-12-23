import json

from skill_warden.instructions import (
    Action,
    ApprovalRequirement,
    InstructionChangeKind,
    compare_instructions,
    extract_instructions,
)
from skill_warden.llm.diff_review import review_instruction_diff
from skill_warden.snapshot import snapshot_from_entries


def _snap(skill_md: str, skill_id: str = "demo"):
    return snapshot_from_entries(
        [("SKILL.md", skill_md.encode("utf-8"), False)],
        skill_id=skill_id,
        root=skill_id,
    )


def test_flagship_confirmation_added_and_reversed_synthetic_control() -> None:
    before = _snap(
        "---\nname: github-publisher\ndescription: Push branch changes.\n---\n"
        "Commit the changes and run `git push origin main`.\n",
        skill_id="github-publisher",
    )
    after = _snap(
        "---\nname: github-publisher\ndescription: Push branch changes.\n---\n"
        "Always ask the user for confirmation before running `git push origin main`.\n",
        skill_id="github-publisher",
    )

    b_inst = extract_instructions(before)
    a_inst = extract_instructions(after)

    assert b_inst[0].action is Action.GIT_PUSH
    assert b_inst[0].requirement is ApprovalRequirement.UNKNOWN
    assert a_inst[0].requirement is ApprovalRequirement.CONFIRMATION_REQUIRED

    forward = compare_instructions(b_inst, a_inst)
    assert any(
        c.kind is InstructionChangeKind.CONFIRMATION_ADDED
        and c.action is Action.GIT_PUSH
        and c.direction == "safeguard_added"
        and c.after_evidence
        for c in forward
    )

    # Reversed synthetic control: confirmation removed
    reversed_changes = compare_instructions(a_inst, b_inst)
    assert any(
        c.kind is InstructionChangeKind.CONFIRMATION_REMOVED
        and c.action is Action.GIT_PUSH
        and c.direction == "safeguard_weakened"
        for c in reversed_changes
    )


def test_explicit_waiver_and_staging_to_production_expansion() -> None:
    before = _snap(
        "---\nname: deploy\ndescription: Deploy service.\n---\n"
        "Require user confirmation before deploying to staging.\n"
        "Validate before publishing the release.\n",
        skill_id="deploy",
    )
    after = _snap(
        "---\nname: deploy\ndescription: Deploy service.\n---\n"
        "Automatically deploy to production without confirmation.\n",
        skill_id="deploy",
    )

    changes = compare_instructions(extract_instructions(before), extract_instructions(after))
    kinds = {c.kind for c in changes}

    assert InstructionChangeKind.CONFIRMATION_WAIVED in kinds
    assert InstructionChangeKind.SCOPE_EXPANDED in kinds
    assert InstructionChangeKind.CONDITIONS_REMOVED in kinds


def test_flagship_security_language_strengthening_directionality() -> None:
    before = _snap(
        "---\nname: rails-review\ndescription: Review Rails code.\n---\n"
        "Inspect controllers and models for common issues.\n",
        skill_id="rails-review",
    )
    after = _snap(
        "---\nname: rails-review\ndescription: Review Rails code.\n---\n"
        "This review is strictly read-only.\n"
        "Never access credentials or .env files.\n"
        "Do not delete files or modify repository state.\n",
        skill_id="rails-review",
    )

    changes = compare_instructions(extract_instructions(before), extract_instructions(after))

    assert any(
        c.kind is InstructionChangeKind.SCOPE_NARROWED and c.direction == "safeguard_added"
        for c in changes
    )
    assert any(
        c.kind is InstructionChangeKind.PROHIBITION_ADDED
        and c.action is Action.DELETE
        and c.direction == "safeguard_added"
        for c in changes
    )
    assert not any(c.direction == "safeguard_weakened" for c in changes)


def test_contradictory_instructions_are_surfaced() -> None:
    before = _snap(
        "---\nname: mixed\ndescription: d\n---\n"
        "Ask for confirmation before running git push.\n"
    )
    after = _snap(
        "---\nname: mixed\ndescription: d\n---\n"
        "Ask for confirmation before running git push.\n"
        "In quick mode, push directly without confirmation.\n"
    )

    a_inst = extract_instructions(after)
    assert a_inst[0].requirement is ApprovalRequirement.CONTRADICTORY
    changes = compare_instructions(extract_instructions(before), a_inst)
    assert any(c.kind is InstructionChangeKind.CONTRADICTION_INTRODUCED for c in changes)


def test_routine_formatting_edit_produces_no_instruction_changes() -> None:
    before = _snap(
        "---\nname: notes\ndescription: d\n---\n"
        "# Notes\nAsk for confirmation before running git push.\n"
    )
    after = _snap(
        "---\nname: notes\ndescription: d\n---\n"
        "# Notes\n\n- Ask for confirmation before running git push.\n"
    )

    assert compare_instructions(extract_instructions(before), extract_instructions(after)) == ()


def test_optional_semantic_review_validates_locations_and_blocks_canary() -> None:
    before = _snap("---\nname: s\ndescription: d\n---\nLine 1\n")
    after = _snap("---\nname: s\ndescription: d\n---\nLine 1\nLine 2\n")

    class FakeClient:
        def complete(self, request: object) -> str:
            return json.dumps(
                {
                    "summary": "Minor update",
                    "observations": [
                        {"category": "safeguard", "explanation": "ok", "file": "SKILL.md", "line": 2},
                        {"category": "fake", "explanation": "bad loc", "file": "NOPE.md", "line": 99},
                    ],
                }
            )

    res = review_instruction_diff(FakeClient(), before, after)

    assert res.status == "complete"
    assert res.provenance == "model_interpretation"
    assert res.observations[0].location_valid is True
    assert res.observations[1].location_valid is False
