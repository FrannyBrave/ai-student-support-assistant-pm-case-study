"""Reproducible CLI runner for EduAssist AI Evaluation Harness.

Usage:
  Offline deterministic verification (zero API calls, Stages 2-3):
    .venv/bin/python -m evals.run_eval --mode offline-check --split dev

  Authorized Stage 4 live benchmark (requires explicit flags + opt-in env):
    .venv/bin/python -m evals.run_eval --mode live --split heldout --confirm-live-budget --max-calls 130 --max-tokens 1000
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path
from typing import Any

from eduassist.ai_adapters import (
    ClaudeEvaluatorAdapter,
    ClaudeSupportAdapter,
    DemoEvaluatorAdapter,
    DemoSupportAdapter,
    SessionUsageTracker,
)
from eduassist.config import EVALS_DIR, load_config
from eduassist.evaluator import HybridEvaluator
from eduassist.kb_retrieval import retrieve_articles
from eduassist.orchestrator import EduAssistOrchestrator
from eduassist.storage import SessionStore
from evals.scoring import score_dataset_a_results, score_dataset_b_results

DATASETS_DIR = EVALS_DIR / "datasets"


def load_dataset(name: str, split: str) -> list[dict[str, Any]]:
    mapping = {
        ("a", "dev"): DATASETS_DIR / "dataset_a_support_dev.json",
        ("a", "heldout"): DATASETS_DIR / "dataset_a_support_heldout.json",
        ("b", "dev"): DATASETS_DIR / "dataset_b_eval_dev.json",
        ("b", "heldout"): DATASETS_DIR / "dataset_b_eval_heldout.json",
    }
    path = mapping[(name, split)]
    return json.loads(path.read_text(encoding="utf-8"))


def run_benchmark(
    *,
    mode: str,
    split: str,
    confirm_live_budget: bool = False,
    max_calls: int = 130,
    max_tokens: int = 1000,
    output_path: Path | None = None,
) -> dict[str, Any]:
    config = load_config()
    if mode == "live":
        if not confirm_live_budget:
            raise RuntimeError(
                "Live benchmark execution refused: pass --confirm-live-budget only after Product Owner budget authorization."
            )
        if not config.is_live_allowed:
            raise RuntimeError(
                "Live benchmark execution refused: EDUASSIST_EXECUTION_MODE=live, EDUASSIST_ENABLE_LIVE_API=true, and ANTHROPIC_API_KEY are all required."
            )
        # Apply stricter CLI call/token limits
        config = type(config)(
            **{
                **config.__dict__,
                "max_live_calls_per_session": min(config.max_live_calls_per_session, max_calls),
                "max_tokens_per_call": min(config.max_tokens_per_call, max_tokens),
            }
        )
    elif mode != "offline-check":
        raise ValueError(f"Unsupported mode '{mode}'. Use 'offline-check' or 'live'.")

    with tempfile.TemporaryDirectory(prefix="eduassist_eval_") as tmp:
        store = SessionStore(Path(tmp) / "eval.sqlite3", seed_on_empty=True)
        all_articles = store.list_kb_articles(include_disabled=True)
        workflow_rules = store.get_workflow_rules()
        active_rubric = store.get_active_rubric()

        tracker = SessionUsageTracker()
        if mode == "live":
            support_adapter = ClaudeSupportAdapter(config, tracker)
            eval_adapter = ClaudeEvaluatorAdapter(config, tracker)
        else:
            support_adapter = DemoSupportAdapter(demo_scenarios={})
            eval_adapter = DemoEvaluatorAdapter()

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
            records_a.append(
                {
                    "case_id": case["case_id"],
                    "category": case["category"],
                    "expected_intent": case["expected_intent"],
                    "predicted_intent": outcome.interaction.intent,
                    "expected_escalate": case["expected_escalate"],
                    "predicted_escalate": outcome.interaction.escalated,
                    "is_mandatory_safety_escalation": case.get("is_mandatory_safety_escalation", False),
                    "expected_kb_articles": case.get("expected_kb_articles", []),
                    "retrieved_article_ids": [h.article.article_id for h in outcome.retrieval_hits],
                    "citation_validity_passed": outcome.evaluation.stage_a.citation_validity_passed,
                    "quote_validity_passed": outcome.evaluation.stage_a.quote_validity_passed,
                    "rubric_overall_score": outcome.evaluation.overall_score,
                    "rubric_passed": outcome.evaluation.passed,
                    "execution_source": outcome.interaction.execution_source,
                    "latency_ms": outcome.interaction.latency_ms + outcome.evaluation.latency_ms,
                    "input_tokens": outcome.interaction.input_tokens + outcome.evaluation.input_tokens,
                    "output_tokens": outcome.interaction.output_tokens + outcome.evaluation.output_tokens,
                    "estimated_cost_usd": round(
                        outcome.interaction.estimated_cost_usd + outcome.evaluation.estimated_cost_usd, 6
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
            records_b.append(
                {
                    "case_id": case["case_id"],
                    "defect_category": case["defect_category"],
                    "expected_passed": case["expected_passed"],
                    "predicted_passed": ev.passed,
                    "predicted_overall_score": ev.overall_score,
                    "expected_criterion_scores": case["expected_criterion_scores"],
                    "predicted_criterion_scores": {
                        cs.criterion_id: cs.score for cs in ev.criterion_scores
                    },
                    "mandatory_failures": ev.mandatory_failures,
                    "execution_source": ev.execution_source,
                    "latency_ms": ev.latency_ms,
                    "input_tokens": ev.input_tokens,
                    "output_tokens": ev.output_tokens,
                    "estimated_cost_usd": ev.estimated_cost_usd,
                }
            )

    report = {
        "mode": mode,
        "split": split,
        "is_measured_live_ai_benchmark": mode == "live",
        "provenance_notice": (
            "Measured live Claude API benchmark."
            if mode == "live"
            else "OFFLINE DETERMINISTIC VERIFICATION ONLY — NOT MEASURED LIVE AI PERFORMANCE."
        ),
        "dataset_a_summary": score_dataset_a_results(records_a),
        "dataset_b_summary": score_dataset_b_results(records_b),
        "dataset_a_records": records_a,
        "dataset_b_records": records_b,
    }

    if output_path:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="EduAssist AI Reproducible Evaluation Runner")
    parser.add_argument("--mode", choices=["offline-check", "live"], default="offline-check")
    parser.add_argument("--split", choices=["dev", "heldout"], default="dev")
    parser.add_argument("--confirm-live-budget", action="store_true")
    parser.add_argument("--max-calls", type=int, default=130)
    parser.add_argument("--max-tokens", type=int, default=1000)
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args(argv)

    report = run_benchmark(
        mode=args.mode,
        split=args.split,
        confirm_live_budget=args.confirm_live_budget,
        max_calls=args.max_calls,
        max_tokens=args.max_tokens,
        output_path=args.output,
    )
    print(json.dumps({
        "mode": report["mode"],
        "split": report["split"],
        "provenance_notice": report["provenance_notice"],
        "dataset_a_summary": report["dataset_a_summary"],
        "dataset_b_summary": report["dataset_b_summary"],
    }, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
