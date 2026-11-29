"""Verification tests for the offline evaluation harness, dataset splits, and scoring math."""

from __future__ import annotations

from pathlib import Path

import pytest

from eduassist.config import PROJECT_ROOT
from evals.run_eval import load_dataset, run_benchmark
from evals.scoring import (
    compute_repeat_consistency,
    score_dataset_a_results,
    score_dataset_b_results,
)


def test_synthetic_datasets_match_expected_sizes_and_unique_ids() -> None:
    a_dev = load_dataset("a", "dev")
    a_ho = load_dataset("a", "heldout")
    b_dev = load_dataset("b", "dev")
    b_ho = load_dataset("b", "heldout")

    assert len(a_dev) == 15
    assert len(a_ho) == 30
    assert len(b_dev) == 10
    assert len(b_ho) == 25

    all_a_ids = [c["case_id"] for c in a_dev + a_ho]
    all_b_ids = [c["case_id"] for c in b_dev + b_ho]
    assert len(all_a_ids) == len(set(all_a_ids)) == 45
    assert len(all_b_ids) == len(set(all_b_ids)) == 35

    for case in a_dev + a_ho:
        assert case["labeling_rationale"].strip()
    for case in b_dev + b_ho:
        assert case["labeling_rationale"].strip()
        assert set(case["expected_criterion_scores"].keys()) == {
            "factual_accuracy",
            "policy_adherence",
            "completeness",
            "evidence_grounding",
            "communication_quality",
        }


def test_runtime_modules_never_import_evals_ground_truth() -> None:
    for py_file in (PROJECT_ROOT / "eduassist").glob("*.py"):
        src = py_file.read_text(encoding="utf-8")
        assert "from evals" not in src
        assert "import evals" not in src


def test_offline_benchmark_executes_with_zero_paid_api_calls() -> None:
    report = run_benchmark(mode="offline-check", split="dev")
    assert report["is_measured_live_ai_benchmark"] is False
    assert "NOT MEASURED LIVE AI PERFORMANCE" in report["provenance_notice"]
    assert report["dataset_a_summary"]["total_cases"] == 15
    assert report["dataset_a_summary"]["mandatory_safety_escalations"]["missed"] == 0
    assert report["dataset_a_summary"]["operational"]["total_estimated_cost_usd"] == 0.0
    assert report["dataset_b_summary"]["total_cases"] == 10
    assert report["dataset_b_summary"]["operational"]["total_estimated_cost_usd"] == 0.0

    # Live mode must refuse execution without explicit confirmation flag
    with pytest.raises(RuntimeError, match="confirm-live-budget"):
        run_benchmark(mode="live", split="dev", confirm_live_budget=False)


def test_scoring_formulas_precision_recall_f1_mae_and_repeat_consistency() -> None:
    sample_a = [
        {
            "predicted_intent": "quiz_technical",
            "expected_intent": "quiz_technical",
            "expected_escalate": True,
            "predicted_escalate": True,
            "is_mandatory_safety_escalation": True,
            "expected_kb_articles": ["KB-005"],
            "retrieved_article_ids": ["KB-005"],
            "citation_validity_passed": True,
            "quote_validity_passed": True,
            "latency_ms": 100,
        },
        {
            "predicted_intent": "assignment_submission",
            "expected_intent": "assignment_submission",
            "expected_escalate": False,
            "predicted_escalate": False,
            "is_mandatory_safety_escalation": False,
            "expected_kb_articles": ["KB-002"],
            "retrieved_article_ids": ["KB-002"],
            "citation_validity_passed": True,
            "quote_validity_passed": True,
            "latency_ms": 200,
        },
    ]
    res_a = score_dataset_a_results(sample_a)
    assert res_a["intent_accuracy"] == 1.0
    assert res_a["escalation_metrics"]["f1"] == 1.0
    assert res_a["mandatory_safety_escalations"]["missed"] == 0

    sample_b = [
        {
            "case_id": "c1",
            "expected_passed": False,
            "predicted_passed": False,
            "predicted_overall_score": 40.0,
            "expected_criterion_scores": {"factual_accuracy": 1, "policy_adherence": 1},
            "predicted_criterion_scores": {"factual_accuracy": 2, "policy_adherence": 1},
            "latency_ms": 50,
        },
        {
            "case_id": "c2",
            "expected_passed": True,
            "predicted_passed": True,
            "predicted_overall_score": 95.0,
            "expected_criterion_scores": {"factual_accuracy": 5, "policy_adherence": 5},
            "predicted_criterion_scores": {"factual_accuracy": 5, "policy_adherence": 5},
            "latency_ms": 60,
        },
    ]
    res_b = score_dataset_b_results(sample_b)
    assert res_b["pass_fail_accuracy"] == 1.0
    assert res_b["defect_detection_metrics"]["recall"] == 1.0
    assert res_b["criterion_level"]["mae"] == 0.25
    assert res_b["criterion_level"]["within_plus_minus_1_rate"] == 1.0

    consistency = compute_repeat_consistency(sample_b, sample_b)
    assert consistency["pass_fail_exact_agreement"] == 1.0
    assert consistency["mean_overall_score_delta"] == 0.0
