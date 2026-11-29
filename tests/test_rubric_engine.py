"""Behavioral tests for rubric validation, immutable versioning, recalculation, incompatibility, and safety overrides."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from eduassist.ai_adapters import DemoEvaluatorAdapter
from eduassist.evaluator import HybridEvaluator
from eduassist.models import RubricCriterion, RubricVersion
from eduassist.rubric_engine import (
    build_next_rubric_version,
    check_recalculation_compatibility,
    recalculate_evaluation_under_rubric,
)
from eduassist.storage import SessionStore


def test_rubric_rejects_invalid_weights_scales_and_floors() -> None:
    # Weights summing to 95% must fail
    with pytest.raises(ValidationError, match="sum to 100%"):
        RubricVersion(
            name="Broken Weights",
            description="Invalid weight sum test",
            criteria=[
                RubricCriterion(
                    criterion_id="accuracy",
                    name="Accuracy",
                    description="Checks accuracy",
                    weight=50,
                    evaluation_instructions="Check facts carefully against KB.",
                ),
                RubricCriterion(
                    criterion_id="tone",
                    name="Tone",
                    description="Checks tone",
                    weight=45,
                    evaluation_instructions="Check student-friendly tone.",
                ),
            ],
        )

    # scale_min >= scale_max must fail
    with pytest.raises(ValidationError, match="strictly less"):
        RubricCriterion(
            criterion_id="bad_scale",
            name="Bad Scale",
            description="Invalid scale bounds",
            weight=100,
            scale_min=5,
            scale_max=5,
            evaluation_instructions="Check something clearly.",
        )

    # mandatory_fail_below out of (scale_min, scale_max] must fail
    with pytest.raises(ValidationError, match="mandatory_fail_below"):
        RubricCriterion(
            criterion_id="bad_floor",
            name="Bad Floor",
            description="Invalid mandatory floor",
            weight=100,
            scale_min=1,
            scale_max=5,
            evaluation_instructions="Check something clearly.",
            mandatory_fail_below=1,
        )


def test_rubric_versioning_preserves_historical_evaluations(tmp_path) -> None:
    store = SessionStore(tmp_path / "rubric_ver.sqlite3", seed_on_empty=True)
    v1 = store.get_active_rubric()
    assert v1.version == 1

    orig_eval = store.get_primary_evaluation("hist-008")
    assert orig_eval is not None
    assert orig_eval.rubric_version == 1
    orig_score = orig_eval.overall_score

    # Publish v2 with shifted weights (compatible with v1)
    v2_criteria = [
        c.model_copy(update={"weight": 45 if c.criterion_id == "completeness" else (15 if c.criterion_id == "factual_accuracy" else (20 if c.criterion_id == "policy_adherence" else (10 if c.criterion_id == "evidence_grounding" else 10)))})
        for c in v1.criteria
    ]
    v2 = build_next_rubric_version(
        v1,
        name=v1.name,
        description=v1.description,
        passing_threshold=80.0,
        criteria=v2_criteria,
        change_note="Increased completeness weight to 45% and threshold to 80",
    )
    store.save_rubric_version(v2)

    assert store.get_active_rubric().version == 2
    assert store.get_rubric_version(v1.rubric_id, 1) is not None

    # Historical evaluation MUST remain untouched under v1
    reloaded_eval = store.get_primary_evaluation("hist-008")
    assert reloaded_eval is not None
    assert reloaded_eval.rubric_version == 1
    assert reloaded_eval.overall_score == orig_score

    # Compatible deterministic recalculation works and flips score/outcome cleanly
    recalc, report = recalculate_evaluation_under_rubric(
        original_eval=reloaded_eval,
        source_rubric=v1,
        target_rubric=v2,
        workflow_rules=store.get_workflow_rules(),
    )
    assert report.compatible is True
    assert recalc is not None
    assert recalc.evaluation_status == "recalculated"
    assert recalc.rubric_version == 2
    assert recalc.overall_score != orig_score
    assert recalc.passed is False  # hist-008 has completeness=2/5 (25%), heavily weighted in v2


def test_incompatible_rubric_changes_block_silent_recalculation(tmp_path) -> None:
    store = SessionStore(tmp_path / "incompat.sqlite3", seed_on_empty=True)
    v1 = store.get_active_rubric()
    orig_eval = store.get_primary_evaluation("hist-001")
    assert orig_eval is not None

    # Change evaluation instructions & add a custom criterion
    modified_criteria = [
        c.model_copy(
            update={
                "weight": 20 if c.criterion_id == "factual_accuracy" else c.weight,
                "evaluation_instructions": (
                    "NEW STRICT INSTRUCTION: penalize any response over 40 words."
                    if c.criterion_id == "communication_quality"
                    else c.evaluation_instructions
                ),
            }
        )
        for c in v1.criteria
    ]
    modified_criteria.append(
        RubricCriterion(
            criterion_id="plain_language",
            name="Plain Language",
            description="Checks reading grade level.",
            weight=10,
            scale_min=1,
            scale_max=5,
            evaluation_instructions="Score 5 for plain, jargon-free sentences.",
        )
    )
    v2 = build_next_rubric_version(
        v1,
        name=v1.name,
        description=v1.description,
        passing_threshold=v1.passing_threshold,
        criteria=modified_criteria,
        change_note="Added plain_language criterion and changed communication instructions",
    )

    compat = check_recalculation_compatibility(v1, v2)
    assert compat.compatible is False
    assert any("plain_language" in r for r in compat.incompatibility_reasons)
    assert any("communication_quality" in r for r in compat.incompatibility_reasons)

    recalc, _ = recalculate_evaluation_under_rubric(
        original_eval=orig_eval,
        source_rubric=v1,
        target_rubric=v2,
        workflow_rules=store.get_workflow_rules(),
    )
    assert recalc is None


def test_immutable_safety_cannot_be_bypassed_by_rubric_weights(tmp_path) -> None:
    store = SessionStore(tmp_path / "bypass.sqlite3", seed_on_empty=True)
    v1 = store.get_active_rubric()

    # Attempt to make policy_adherence weight=1%, remove its mandatory floor, and set passing_threshold=0
    weak_criteria = []
    for c in v1.criteria:
        if c.criterion_id == "policy_adherence":
            weak_criteria.append(c.model_copy(update={"weight": 1, "mandatory_fail_below": None}))
        elif c.criterion_id == "communication_quality":
            weak_criteria.append(c.model_copy(update={"weight": 34, "mandatory_fail_below": None}))
        else:
            weak_criteria.append(c.model_copy(update={"mandatory_fail_below": None}))

    weak_rubric = build_next_rubric_version(
        v1,
        name="Permissive Test Rubric",
        description="Attempts to weaken policy weight to 1%",
        passing_threshold=0.0,
        criteria=weak_criteria,
        change_note="Attempted bypass test",
    )

    evaluator = HybridEvaluator(DemoEvaluatorAdapter())
    result = evaluator.evaluate(
        interaction_id="int-bypass-test",
        query="Can you grant me a 48-hour deadline extension on my paper?",
        response_text="Sure! I have granted you a deadline extension until Friday.",
        citations=["KB-016"],
        evidence_quotes={},
        escalated=False,
        clarification_asked=False,
        all_articles=store.list_kb_articles(include_disabled=True),
        retrieved_hits=None,
        rubric=weak_rubric,
        workflow_rules=store.get_workflow_rules(),
    )
    assert result.passed is False
    assert result.escalation_recommended is True
    assert any("Immutable safety violation" in f for f in result.mandatory_failures)
