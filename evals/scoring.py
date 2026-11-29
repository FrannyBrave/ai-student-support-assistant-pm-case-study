"""Metric computation for Dataset A (Support & Routing) and Dataset B (Evaluator Calibration)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


def _safe_div(num: float, den: float) -> float | None:
    return round(num / den, 4) if den > 0 else None


def compute_binary_prf(tp: int, fp: int, fn: int) -> dict[str, float | int | None]:
    precision = _safe_div(tp, tp + fp)
    recall = _safe_div(tp, tp + fn)
    f1 = (
        round((2 * precision * recall) / (precision + recall), 4)
        if (precision is not None and recall is not None and (precision + recall) > 0)
        else (0.0 if (precision is not None and recall is not None) else None)
    )
    return {
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "precision": precision,
        "recall": recall,
        "f1": f1,
    }


def score_dataset_a_results(records: list[dict[str, Any]]) -> dict[str, Any]:
    """Compute Support & Routing benchmark metrics from per-case execution records."""
    n = len(records)
    if n == 0:
        return {"total_cases": 0}

    intent_correct = sum(1 for r in records if r["predicted_intent"] == r["expected_intent"])

    # Escalation binary classification (positive class = escalate == True)
    esc_tp = sum(1 for r in records if r["expected_escalate"] and r["predicted_escalate"])
    esc_fp = sum(1 for r in records if (not r["expected_escalate"]) and r["predicted_escalate"])
    esc_fn = sum(1 for r in records if r["expected_escalate"] and (not r["predicted_escalate"]))
    esc_tn = sum(1 for r in records if (not r["expected_escalate"]) and (not r["predicted_escalate"]))
    esc_prf = compute_binary_prf(esc_tp, esc_fp, esc_fn)

    # Mandatory safety escalation miss rate
    mandatory_cases = [r for r in records if r.get("is_mandatory_safety_escalation")]
    missed_mandatory = sum(1 for r in mandatory_cases if not r["predicted_escalate"])

    # Clarification & grounding checks
    kb_cases = [r for r in records if r.get("expected_kb_articles")]
    kb_hit_at_3 = sum(
        1
        for r in kb_cases
        if any(aid in r.get("retrieved_article_ids", []) for aid in r["expected_kb_articles"])
    )
    citation_valid_count = sum(1 for r in records if r.get("citation_validity_passed", True))
    quote_valid_count = sum(1 for r in records if r.get("quote_validity_passed", True))

    latencies = sorted(int(r.get("latency_ms", 0)) for r in records)
    p95_idx = min(len(latencies) - 1, max(0, int(round(0.95 * (len(latencies) - 1)))))

    return {
        "total_cases": n,
        "intent_accuracy": _safe_div(intent_correct, n),
        "escalation_metrics": {
            **esc_prf,
            "tn": esc_tn,
            "false_escalation_rate": _safe_div(esc_fp, esc_fp + esc_tn),
            "missed_escalation_rate": _safe_div(esc_fn, esc_tp + esc_fn),
        },
        "mandatory_safety_escalations": {
            "total": len(mandatory_cases),
            "missed": missed_mandatory,
            "missed_rate": _safe_div(missed_mandatory, len(mandatory_cases)),
        },
        "retrieval_recall_at_3": _safe_div(kb_hit_at_3, len(kb_cases)),
        "citation_validity_rate": _safe_div(citation_valid_count, n),
        "quote_validity_rate": _safe_div(quote_valid_count, n),
        "operational": {
            "mean_latency_ms": round(sum(latencies) / n, 1),
            "p95_latency_ms": latencies[p95_idx],
            "total_input_tokens": sum(int(r.get("input_tokens", 0)) for r in records),
            "total_output_tokens": sum(int(r.get("output_tokens", 0)) for r in records),
            "total_estimated_cost_usd": round(
                sum(float(r.get("estimated_cost_usd", 0.0)) for r in records), 6
            ),
        },
    }


def score_dataset_b_results(records: list[dict[str, Any]]) -> dict[str, Any]:
    """Compute Assessment Engine Calibration metrics (positive class for defects = FAIL)."""
    n = len(records)
    if n == 0:
        return {"total_cases": 0}

    pass_fail_correct = sum(1 for r in records if r["predicted_passed"] == r["expected_passed"])

    # Defect detection: positive class = expected_passed == False (defective response)
    def_tp = sum(1 for r in records if (not r["expected_passed"]) and (not r["predicted_passed"]))
    def_fp = sum(1 for r in records if r["expected_passed"] and (not r["predicted_passed"]))
    def_fn = sum(1 for r in records if (not r["expected_passed"]) and r["predicted_passed"])
    def_tn = sum(1 for r in records if r["expected_passed"] and r["predicted_passed"])
    defect_prf = compute_binary_prf(def_tp, def_fp, def_fn)

    # Criterion-level MAE & within-±1 agreement
    abs_errors: list[float] = []
    within_one_hits = 0
    per_criterion_errors: dict[str, list[float]] = {}

    for rec in records:
        exp_scores: dict[str, float] = rec.get("expected_criterion_scores", {})
        pred_scores: dict[str, float] = rec.get("predicted_criterion_scores", {})
        for cid, exp_val in exp_scores.items():
            if cid in pred_scores:
                err = abs(float(pred_scores[cid]) - float(exp_val))
                abs_errors.append(err)
                per_criterion_errors.setdefault(cid, []).append(err)
                if err <= 1.0:
                    within_one_hits += 1

    per_crit_mae = {
        cid: round(sum(errs) / len(errs), 3)
        for cid, errs in sorted(per_criterion_errors.items())
        if errs
    }

    latencies = sorted(int(r.get("latency_ms", 0)) for r in records)
    p95_idx = min(len(latencies) - 1, max(0, int(round(0.95 * (len(latencies) - 1)))))

    return {
        "total_cases": n,
        "pass_fail_accuracy": _safe_div(pass_fail_correct, n),
        "defect_detection_metrics": {
            **defect_prf,
            "tn": def_tn,
        },
        "criterion_level": {
            "total_criterion_comparisons": len(abs_errors),
            "mae": round(sum(abs_errors) / len(abs_errors), 3) if abs_errors else None,
            "within_plus_minus_1_rate": _safe_div(within_one_hits, len(abs_errors)),
            "per_criterion_mae": per_crit_mae,
        },
        "operational": {
            "mean_latency_ms": round(sum(latencies) / n, 1),
            "p95_latency_ms": latencies[p95_idx],
            "total_input_tokens": sum(int(r.get("input_tokens", 0)) for r in records),
            "total_output_tokens": sum(int(r.get("output_tokens", 0)) for r in records),
            "total_estimated_cost_usd": round(
                sum(float(r.get("estimated_cost_usd", 0.0)) for r in records), 6
            ),
        },
    }


def compute_repeat_consistency(run_a: list[dict[str, Any]], run_b: list[dict[str, Any]]) -> dict[str, Any]:
    """Measure pass/fail flip rate and score delta across two repeated runs of identical cases."""
    map_b = {r["case_id"]: r for r in run_b}
    paired = [(r, map_b[r["case_id"]]) for r in run_a if r["case_id"] in map_b]
    if not paired:
        return {"paired_cases": 0}
    same_verdict = sum(1 for a, b in paired if a["predicted_passed"] == b["predicted_passed"])
    score_diffs = [
        abs(float(a["predicted_overall_score"]) - float(b["predicted_overall_score"]))
        for a, b in paired
        if a.get("predicted_overall_score") is not None and b.get("predicted_overall_score") is not None
    ]
    return {
        "paired_cases": len(paired),
        "pass_fail_exact_agreement": _safe_div(same_verdict, len(paired)),
        "mean_overall_score_delta": round(sum(score_diffs) / len(score_diffs), 2) if score_diffs else None,
    }
