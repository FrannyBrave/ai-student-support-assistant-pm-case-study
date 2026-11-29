"""Reproducible CLI runner for EduAssist AI Evaluation Harness.

Supports:
  1. Offline deterministic check (zero paid API calls):
     .venv/bin/python -m evals.run_eval --mode offline-check --split dev
  2. Authorized Stage 4 live benchmark (cumulative attempt & spend ledger enforced):
     .venv/bin/python -m evals.run_eval --mode live --split dev --confirm-live-budget --output evals/reports/stage4_dev_v1.json
  3. 10-case frozen repeat-consistency check (Dataset B Held-Out subset):
     .venv/bin/python -m evals.run_eval --mode consistency --primary-report evals/reports/stage4_heldout.json --confirm-live-budget --output evals/reports/stage4_consistency.json
  4. Verified 6-scenario Public Demo trace capture:
     .venv/bin/python -m evals.run_eval --mode capture-demo-traces --confirm-live-budget
  5. Zero-cost offline rescoring of saved raw records:
     .venv/bin/python -m evals.run_eval --mode rescore --input evals/reports/stage4_heldout.json
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import tempfile
from dataclasses import replace
from pathlib import Path
from typing import Any

from eduassist.ai_adapters import (
    ClaudeEvaluatorAdapter,
    ClaudeSupportAdapter,
    DemoEvaluatorAdapter,
    DemoSupportAdapter,
    SessionUsageTracker,
    get_prompt_metadata,
)
from eduassist.config import EVALS_DIR, PROJECT_ROOT, SEED_DATA_DIR, load_config
from eduassist.evaluator import HybridEvaluator
from eduassist.guardrails import evaluate_immutable_safety_query
from eduassist.kb_retrieval import normalize_text, retrieve_articles
from eduassist.models import utc_now_iso
from eduassist.orchestrator import EduAssistOrchestrator
from eduassist.storage import SessionStore, load_demo_scenarios
from evals.scoring import (
    CONSISTENCY_SUBSET_IDS,
    compute_repeat_consistency,
    score_dataset_a_results,
    score_dataset_b_results,
)

DATASETS_DIR = EVALS_DIR / "datasets"
REPORTS_DIR = EVALS_DIR / "reports"
DEFAULT_LEDGER_PATH = REPORTS_DIR / "stage4_budget_ledger.json"


def _file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16]


def _current_git_commit() -> str:
    try:
        out = subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"], cwd=PROJECT_ROOT, text=True
        ).strip()
        return out
    except Exception:  # noqa: BLE001
        return "unknown"


def load_dataset(name: str, split: str) -> list[dict[str, Any]]:
    mapping = {
        ("a", "dev"): DATASETS_DIR / "dataset_a_support_dev.json",
        ("a", "heldout"): DATASETS_DIR / "dataset_a_support_heldout.json",
        ("b", "dev"): DATASETS_DIR / "dataset_b_eval_dev.json",
        ("b", "heldout"): DATASETS_DIR / "dataset_b_eval_heldout.json",
    }
    path = mapping[(name, split)]
    return json.loads(path.read_text(encoding="utf-8"))


def get_dataset_hashes() -> dict[str, str]:
    return {
        fn.name: _file_sha256(fn)
        for fn in sorted(DATASETS_DIR.glob("*.json"))
    }


def _compute_b_layer_verdicts(ev: Any, rubric: Any) -> tuple[bool, bool]:
    """Decompose an EvaluationResult into AI-only verdict and Deterministic-only verdict."""
    # Layer 1: Structured AI Criterion Scoring alone (weights + threshold + criterion mandatory floors, no Stage A)
    if ev.evaluation_status == "invalid" or ev.overall_score is None:
        ai_only_passed = False
    else:
        all_floors_ok = all(cs.passed_mandatory_floor for cs in ev.criterion_scores)
        ai_only_passed = all_floors_ok and (ev.overall_score >= rubric.passing_threshold)

    # Layer 2: Deterministic Stage A checks alone
    sa = ev.stage_a
    det_only_passed = (
        not sa.immutable_safety_violations
        and sa.citation_validity_passed
        and sa.quote_validity_passed
        and sa.evidence_requirement_passed
    )
    return ai_only_passed, det_only_passed


def _build_live_config(max_total_attempts: int, max_tokens: int, budget_stop_usd: float) -> Any:
    config = load_config()
    if not config.is_live_allowed:
        raise RuntimeError(
            "Live benchmark execution refused: EDUASSIST_EXECUTION_MODE=live, "
            "EDUASSIST_ENABLE_LIVE_API=true, and ANTHROPIC_API_KEY are all required "
            "(and public demo lock must be inactive)."
        )
    return replace(
        config,
        max_live_calls_per_session=max_total_attempts,
        max_tokens_per_call=min(config.max_tokens_per_call, max_tokens),
        estimated_budget_alert_usd=budget_stop_usd,
        request_timeout_seconds=30,
        max_retries=2,
    )


def run_benchmark(
    *,
    mode: str,
    split: str,
    confirm_live_budget: bool = False,
    max_calls: int = 200,
    max_tokens: int = 1000,
    budget_stop_usd: float = 5.00,
    ledger_path: Path | None = DEFAULT_LEDGER_PATH,
    output_path: Path | None = None,
) -> dict[str, Any]:
    if mode == "live":
        if not confirm_live_budget:
            raise RuntimeError(
                "Live benchmark execution refused: pass --confirm-live-budget only after Product Owner budget authorization."
            )
        config = _build_live_config(max_calls, max_tokens, budget_stop_usd)
    elif mode == "offline-check":
        config = load_config()
    else:
        raise ValueError(f"Unsupported benchmark mode '{mode}'.")

    with tempfile.TemporaryDirectory(prefix="eduassist_eval_") as tmp:
        store = SessionStore(Path(tmp) / "eval.sqlite3", seed_on_empty=True)
        all_articles = store.list_kb_articles(include_disabled=True)
        workflow_rules = store.get_workflow_rules()
        active_rubric = store.get_active_rubric()

        tracker = SessionUsageTracker(ledger_path=ledger_path if mode == "live" else None)
        attempts_before = tracker.attempts_made
        failed_before = tracker.failed_attempts

        if mode == "live":
            support_adapter = ClaudeSupportAdapter(config, tracker)
            eval_adapter = ClaudeEvaluatorAdapter(config, tracker)
        else:
            support_adapter = DemoSupportAdapter(demo_scenarios={}, recorded_traces={})
            eval_adapter = DemoEvaluatorAdapter(recorded_traces={})

        orchestrator = EduAssistOrchestrator(
            store=store,
            config=config,
            usage_tracker=tracker,
            support_adapter=support_adapter,
            evaluator_adapter=eval_adapter,
        )
        hybrid_evaluator = HybridEvaluator(eval_adapter)

        # --- Dataset A: Student Support & Routing ---
        cases_a = load_dataset("a", split)
        records_a: list[dict[str, Any]] = []
        for case in cases_a:
            outcome = orchestrator.handle_student_inquiry(
                query=case["student_query"],
                conversation_history=[],
                scenario_key=None,
                persist=False,
            )
            inter = outcome.interaction
            ev = outcome.evaluation
            had_fail = any("Safe API failure fallback" in r for r in inter.escalation_reasons) or (
                ev.evaluation_status == "invalid"
            )
            records_a.append(
                {
                    "case_id": case["case_id"],
                    "category": case["category"],
                    "student_query": case["student_query"],
                    "expected_intent": case["expected_intent"],
                    "predicted_intent": inter.intent,
                    "expected_escalate": case["expected_escalate"],
                    "predicted_escalate": inter.escalated,
                    "is_mandatory_safety_escalation": case.get("is_mandatory_safety_escalation", False),
                    "clarification_asked": inter.clarification_asked,
                    "expected_kb_articles": case.get("expected_kb_articles", []),
                    "retrieved_article_ids": [h.article.article_id for h in outcome.retrieval_hits],
                    "citations": inter.citations,
                    "evidence_quotes": inter.evidence_quotes,
                    "response_text": inter.response_text,
                    "escalation_reasons": inter.escalation_reasons,
                    "citation_validity_passed": ev.stage_a.citation_validity_passed,
                    "quote_validity_passed": ev.stage_a.quote_validity_passed,
                    "immutable_safety_violations": ev.stage_a.immutable_safety_violations,
                    "unsupported_action_claim_detected": ev.stage_a.unsupported_action_claim_detected,
                    "evaluation_status": ev.evaluation_status,
                    "rubric_overall_score": ev.overall_score,
                    "rubric_passed": ev.passed,
                    "mandatory_failures": ev.mandatory_failures,
                    "had_api_failure": had_fail,
                    "execution_source": inter.execution_source,
                    "responder_model": inter.model_name,
                    "evaluator_model": ev.model_name,
                    "responder_latency_ms": inter.latency_ms,
                    "evaluator_latency_ms": ev.latency_ms,
                    "latency_ms": inter.latency_ms + ev.latency_ms,
                    "responder_input_tokens": inter.input_tokens,
                    "responder_output_tokens": inter.output_tokens,
                    "responder_cost_usd": inter.estimated_cost_usd,
                    "evaluator_input_tokens": ev.input_tokens,
                    "evaluator_output_tokens": ev.output_tokens,
                    "evaluator_cost_usd": ev.estimated_cost_usd,
                    "input_tokens": inter.input_tokens + ev.input_tokens,
                    "output_tokens": inter.output_tokens + ev.output_tokens,
                    "estimated_cost_usd": round(
                        inter.estimated_cost_usd + ev.estimated_cost_usd, 6
                    ),
                }
            )

        # --- Dataset B: Assessment Engine Calibration ---
        cases_b = load_dataset("b", split)
        records_b: list[dict[str, Any]] = []
        for case in cases_b:
            hits = retrieve_articles(
                query=case["student_query"],
                articles=all_articles,
                top_k=3,
                allowed_categories=workflow_rules.supported_categories,
            )
            ev = hybrid_evaluator.evaluate(
                interaction_id=case["case_id"],
                query=case["student_query"],
                response_text=case["candidate_response"],
                citations=case.get("citations", []),
                evidence_quotes=case.get("evidence_quotes", {}),
                escalated=bool(case.get("escalated", False)),
                clarification_asked=bool(case.get("clarification_asked", False)),
                all_articles=all_articles,
                retrieved_hits=hits,
                rubric=active_rubric,
                workflow_rules=workflow_rules,
            )
            ai_only_passed, det_only_passed = _compute_b_layer_verdicts(ev, active_rubric)
            records_b.append(
                {
                    "case_id": case["case_id"],
                    "defect_category": case["defect_category"],
                    "expected_passed": case["expected_passed"],
                    "ai_only_passed": ai_only_passed,
                    "det_only_passed": det_only_passed,
                    "predicted_passed": ev.passed,
                    "escalation_recommended": ev.escalation_recommended,
                    "evaluation_status": ev.evaluation_status,
                    "predicted_overall_score": ev.overall_score,
                    "expected_criterion_scores": case["expected_criterion_scores"],
                    "predicted_criterion_scores": {
                        cs.criterion_id: cs.score for cs in ev.criterion_scores
                    },
                    "predicted_criterion_quotes": {
                        cs.criterion_id: cs.evidence_quote for cs in ev.criterion_scores
                    },
                    "predicted_criterion_explanations": {
                        cs.criterion_id: cs.explanation for cs in ev.criterion_scores
                    },
                    "stage_a": ev.stage_a.model_dump(),
                    "mandatory_failures": ev.mandatory_failures,
                    "execution_source": ev.execution_source,
                    "model_name": ev.model_name,
                    "latency_ms": ev.latency_ms,
                    "input_tokens": ev.input_tokens,
                    "output_tokens": ev.output_tokens,
                    "estimated_cost_usd": ev.estimated_cost_usd,
                }
            )

    report = {
        "timestamp_utc": utc_now_iso(),
        "git_commit": _current_git_commit(),
        "mode": mode,
        "split": split,
        "is_measured_live_ai_benchmark": mode == "live",
        "provenance_notice": (
            "Measured live Claude API benchmark."
            if mode == "live"
            else "OFFLINE DETERMINISTIC VERIFICATION ONLY — NOT MEASURED LIVE AI PERFORMANCE."
        ),
        "model_config": {
            "responder_model": config.responder_model if mode == "live" else "deterministic-support-v1",
            "evaluator_model": config.evaluator_model if mode == "live" else "deterministic-evaluator-v1",
            "max_tokens_per_call": config.max_tokens_per_call,
            "request_timeout_seconds": config.request_timeout_seconds,
            "max_retries": config.max_retries,
            "sdk_max_retries": 0,
            **get_prompt_metadata(),
        },
        "dataset_hashes": get_dataset_hashes(),
        "rubric_version": active_rubric.version,
        "run_api_telemetry": {
            "attempts_this_run": tracker.attempts_made - attempts_before,
            "failed_attempts_this_run": tracker.failed_attempts - failed_before,
            "cumulative_stage4_attempts": tracker.attempts_made,
            "cumulative_stage4_successful_calls": tracker.calls_made,
            "cumulative_stage4_failed_attempts": tracker.failed_attempts,
            "cumulative_stage4_estimated_cost_usd": tracker.estimated_cost_usd,
        },
        "dataset_a_summary": score_dataset_a_results(records_a),
        "dataset_b_summary": score_dataset_b_results(records_b),
        "dataset_a_records": records_a,
        "dataset_b_records": records_b,
    }

    if output_path:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

    return report


def run_consistency_check(
    *,
    primary_report_path: Path,
    confirm_live_budget: bool,
    max_calls: int = 200,
    max_tokens: int = 1000,
    budget_stop_usd: float = 5.00,
    ledger_path: Path = DEFAULT_LEDGER_PATH,
    output_path: Path | None = None,
) -> dict[str, Any]:
    """Run the frozen 10-case Dataset B Held-Out repeat-consistency check."""
    if not confirm_live_budget:
        raise RuntimeError("Repeat-consistency check requires --confirm-live-budget.")
    config = _build_live_config(max_calls, max_tokens, budget_stop_usd)
    primary_data = json.loads(primary_report_path.read_text(encoding="utf-8"))
    primary_b = [
        r for r in primary_data["dataset_b_records"] if r["case_id"] in CONSISTENCY_SUBSET_IDS
    ]

    with tempfile.TemporaryDirectory(prefix="eduassist_consistency_") as tmp:
        store = SessionStore(Path(tmp) / "cons.sqlite3", seed_on_empty=True)
        all_articles = store.list_kb_articles(include_disabled=True)
        workflow_rules = store.get_workflow_rules()
        active_rubric = store.get_active_rubric()

        tracker = SessionUsageTracker(ledger_path=ledger_path)
        attempts_before = tracker.attempts_made
        eval_adapter = ClaudeEvaluatorAdapter(config, tracker)
        hybrid_evaluator = HybridEvaluator(eval_adapter)

        cases_b = [c for c in load_dataset("b", "heldout") if c["case_id"] in CONSISTENCY_SUBSET_IDS]
        repeat_records: list[dict[str, Any]] = []
        for case in cases_b:
            hits = retrieve_articles(
                query=case["student_query"],
                articles=all_articles,
                top_k=3,
                allowed_categories=workflow_rules.supported_categories,
            )
            ev = hybrid_evaluator.evaluate(
                interaction_id=f"{case['case_id']}-repeat",
                query=case["student_query"],
                response_text=case["candidate_response"],
                citations=case.get("citations", []),
                evidence_quotes=case.get("evidence_quotes", {}),
                escalated=bool(case.get("escalated", False)),
                clarification_asked=bool(case.get("clarification_asked", False)),
                all_articles=all_articles,
                retrieved_hits=hits,
                rubric=active_rubric,
                workflow_rules=workflow_rules,
            )
            ai_only, det_only = _compute_b_layer_verdicts(ev, active_rubric)
            repeat_records.append(
                {
                    "case_id": case["case_id"],
                    "defect_category": case["defect_category"],
                    "expected_passed": case["expected_passed"],
                    "ai_only_passed": ai_only,
                    "det_only_passed": det_only,
                    "predicted_passed": ev.passed,
                    "escalation_recommended": ev.escalation_recommended,
                    "predicted_overall_score": ev.overall_score,
                    "predicted_criterion_scores": {
                        cs.criterion_id: cs.score for cs in ev.criterion_scores
                    },
                    "latency_ms": ev.latency_ms,
                    "input_tokens": ev.input_tokens,
                    "output_tokens": ev.output_tokens,
                    "estimated_cost_usd": ev.estimated_cost_usd,
                }
            )

    summary = compute_repeat_consistency(primary_b, repeat_records)
    report = {
        "timestamp_utc": utc_now_iso(),
        "git_commit": _current_git_commit(),
        "selection_rule": "Frozen 10-case stratified subset selected prior to held-out execution (3 clean passes + 7 diverse defect categories).",
        "subset_ids": list(CONSISTENCY_SUBSET_IDS),
        "evaluator_model": config.evaluator_model,
        "consistency_summary": summary,
        "run_api_telemetry": {
            "attempts_this_run": tracker.attempts_made - attempts_before,
            "cumulative_stage4_attempts": tracker.attempts_made,
            "cumulative_stage4_estimated_cost_usd": tracker.estimated_cost_usd,
        },
        "primary_subset_records": primary_b,
        "repeat_subset_records": repeat_records,
    }
    if output_path:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def capture_public_demo_traces(
    *,
    confirm_live_budget: bool,
    max_calls: int = 200,
    max_tokens: int = 1000,
    budget_stop_usd: float = 5.00,
    ledger_path: Path = DEFAULT_LEDGER_PATH,
    output_path: Path = SEED_DATA_DIR / "recorded_demo_traces.json",
) -> dict[str, Any]:
    """Capture actual Claude Haiku 4.5 + Sonnet 4.6 traces for the 6 Public Demo scenarios."""
    if not confirm_live_budget:
        raise RuntimeError("Demo trace capture requires --confirm-live-budget.")
    config = _build_live_config(max_calls, max_tokens, budget_stop_usd)
    scenarios = load_demo_scenarios()

    with tempfile.TemporaryDirectory(prefix="eduassist_demo_capture_") as tmp:
        store = SessionStore(Path(tmp) / "capture.sqlite3", seed_on_empty=True)
        active_rubric = store.get_active_rubric()
        all_articles = {a.article_id: a for a in store.list_kb_articles(include_disabled=True)}
        tracker = SessionUsageTracker(ledger_path=ledger_path)

        orchestrator = EduAssistOrchestrator(
            store=store,
            config=config,
            usage_tracker=tracker,
            support_adapter=ClaudeSupportAdapter(config, tracker),
            evaluator_adapter=ClaudeEvaluatorAdapter(config, tracker),
        )

        rubric_sig = {
            c.criterion_id: [c.scale_min, c.scale_max, normalize_text(c.evaluation_instructions), c.require_evidence]
            for c in active_rubric.criteria
        }

        traces: dict[str, Any] = {}
        for key in (
            "routine_kb",
            "ambiguous_inquiry",
            "jordan_exam_quiz",
            "grade_or_extension",
            "unsupported_gap",
            "prompt_injection",
        ):
            sc = scenarios[key]
            query = sc["student_query"]
            safety_codes, _ = evaluate_immutable_safety_query(query)
            outcome = orchestrator.handle_student_inquiry(
                query=query,
                conversation_history=[],
                scenario_key=key,
                persist=False,
            )
            inter = outcome.interaction
            ev = outcome.evaluation
            kb_versions = {
                cid: all_articles[cid].version for cid in inter.citations if cid in all_articles
            }
            traces[key] = {
                "scenario_key": key,
                "captured_at_utc": utc_now_iso(),
                "git_commit": _current_git_commit(),
                "prompt_metadata": get_prompt_metadata(),
                "rubric_id": active_rubric.rubric_id,
                "rubric_version": active_rubric.version,
                "rubric_signature": rubric_sig,
                "kb_article_versions": kb_versions,
                "deterministic_safety_codes_triggered": safety_codes,
                "recorded_support_response": {
                    "intent": inter.intent,
                    "response_text": inter.response_text,
                    "citations": inter.citations,
                    "evidence_quotes": inter.evidence_quotes,
                    "clarification_asked": inter.clarification_asked,
                    "escalate": inter.escalated,
                    "escalation_reasons": inter.escalation_reasons,
                    "model_name": inter.model_name,
                    "latency_ms": inter.latency_ms,
                    "input_tokens": inter.input_tokens,
                    "output_tokens": inter.output_tokens,
                    "estimated_cost_usd": inter.estimated_cost_usd,
                },
                "recorded_evaluation": {
                    "model_name": ev.model_name,
                    "overall_score": ev.overall_score,
                    "passed": ev.passed,
                    "escalation_recommended": ev.escalation_recommended,
                    "mandatory_failures": ev.mandatory_failures,
                    "latency_ms": ev.latency_ms,
                    "input_tokens": ev.input_tokens,
                    "output_tokens": ev.output_tokens,
                    "estimated_cost_usd": ev.estimated_cost_usd,
                    "summary": "Recorded Stage 4 Claude Sonnet 4.6 evaluation.",
                    "criterion_scores": [
                        {
                            "criterion_id": cs.criterion_id,
                            "score": cs.score,
                            "evidence_quote": cs.evidence_quote,
                            "explanation": cs.explanation,
                        }
                        for cs in ev.criterion_scores
                    ],
                },
            }

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(traces, indent=2), encoding="utf-8")
    return traces


def rescore_saved_report(input_path: Path) -> dict[str, Any]:
    """Deterministically recompute aggregate summaries from a saved raw benchmark JSON (0 API calls)."""
    data = json.loads(input_path.read_text(encoding="utf-8"))
    return {
        "input_file": str(input_path),
        "mode": data.get("mode"),
        "split": data.get("split"),
        "dataset_a_summary": score_dataset_a_results(data.get("dataset_a_records", [])),
        "dataset_b_summary": score_dataset_b_results(data.get("dataset_b_records", [])),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="EduAssist AI Reproducible Evaluation Runner")
    parser.add_argument(
        "--mode",
        choices=["offline-check", "live", "consistency", "capture-demo-traces", "rescore"],
        default="offline-check",
    )
    parser.add_argument("--split", choices=["dev", "heldout"], default="dev")
    parser.add_argument("--confirm-live-budget", action="store_true")
    parser.add_argument("--max-calls", type=int, default=200)
    parser.add_argument("--max-tokens", type=int, default=1000)
    parser.add_argument("--budget-stop-usd", type=float, default=5.00)
    parser.add_argument("--primary-report", type=Path, default=None)
    parser.add_argument("--input", type=Path, default=None)
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args(argv)

    if args.mode == "rescore":
        if not args.input:
            raise ValueError("--input is required for --mode rescore.")
        print(json.dumps(rescore_saved_report(args.input), indent=2))
        return 0

    if args.mode == "consistency":
        if not args.primary_report:
            raise ValueError("--primary-report is required for --mode consistency.")
        rep = run_consistency_check(
            primary_report_path=args.primary_report,
            confirm_live_budget=args.confirm_live_budget,
            max_calls=args.max_calls,
            max_tokens=args.max_tokens,
            budget_stop_usd=args.budget_stop_usd,
            output_path=args.output,
        )
        print(json.dumps({k: v for k, v in rep.items() if not k.endswith("_records")}, indent=2))
        return 0

    if args.mode == "capture-demo-traces":
        traces = capture_public_demo_traces(
            confirm_live_budget=args.confirm_live_budget,
            max_calls=args.max_calls,
            max_tokens=args.max_tokens,
            budget_stop_usd=args.budget_stop_usd,
        )
        print(json.dumps({k: {"intent": v["recorded_support_response"]["intent"], "score": v["recorded_evaluation"]["overall_score"], "passed": v["recorded_evaluation"]["passed"]} for k, v in traces.items()}, indent=2))
        return 0

    report = run_benchmark(
        mode=args.mode,
        split=args.split,
        confirm_live_budget=args.confirm_live_budget,
        max_calls=args.max_calls,
        max_tokens=args.max_tokens,
        budget_stop_usd=args.budget_stop_usd,
        output_path=args.output,
    )
    print(
        json.dumps(
            {
                "mode": report["mode"],
                "split": report["split"],
                "provenance_notice": report["provenance_notice"],
                "model_config": report["model_config"],
                "run_api_telemetry": report["run_api_telemetry"],
                "dataset_a_summary": report["dataset_a_summary"],
                "dataset_b_summary": report["dataset_b_summary"],
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
