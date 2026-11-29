"""Stage 4 Security, Provenance, Offline Rescore, and End-to-End Developer UAT (Journeys A-G)."""

from __future__ import annotations

from pathlib import Path

from eduassist.analytics import compute_operational_analytics, compute_product_intelligence
from eduassist.config import EVALS_DIR, SEED_DATA_DIR, load_config
from eduassist.models import HumanReviewRecord, ProductOpportunity, RubricCriterion
from eduassist.orchestrator import EduAssistOrchestrator
from eduassist.rubric_engine import (
    build_next_rubric_version,
    check_recalculation_compatibility,
    recalculate_evaluation_under_rubric,
)
from eduassist.storage import SessionStore, load_demo_scenarios
from evals.run_eval import rescore_saved_report


def test_recorded_claude_demo_traces_preserve_provenance_and_invalidate_on_kb_or_rubric_change(tmp_path) -> None:
    """Section 9: Recorded Claude traces replay ONLY when KB & rubric match; changes never fake a new AI eval."""
    assert (SEED_DATA_DIR / "recorded_demo_traces.json").exists()
    store = SessionStore(tmp_path / "trace_prov.sqlite3", seed_on_empty=True)
    cfg = load_config(env={}, load_dotenv_file=False)
    orch = EduAssistOrchestrator(store=store, config=cfg)
    scenarios = load_demo_scenarios()

    # Baseline Rubric v1 + active KB -> replays verified recorded_claude_trace
    res_base = orch.handle_student_inquiry(
        query=scenarios["routine_kb"]["student_query"],
        scenario_key="routine_kb",
    )
    assert res_base.interaction.execution_source == "recorded_claude_trace"
    assert res_base.evaluation.execution_source == "recorded_claude_trace"
    assert res_base.interaction.model_name == "claude-haiku-4-5-20251001"
    assert res_base.evaluation.model_name == "claude-sonnet-4-6"

    # Disable cited KB-002 -> MUST NOT serve stale recorded Claude response; falls back transparently
    store.set_kb_article_enabled("KB-002", False)
    res_kb_disabled = orch.handle_student_inquiry(
        query=scenarios["routine_kb"]["student_query"],
        scenario_key="routine_kb",
    )
    assert res_kb_disabled.interaction.execution_source != "recorded_claude_trace"
    assert "KB-002" not in res_kb_disabled.interaction.citations

    # Re-enable KB-002, then publish an incompatible Rubric v2 (edited instructions) -> evaluation MUST NOT replay stale Claude scores
    store.set_kb_article_enabled("KB-002", True)
    v1 = store.get_active_rubric()
    mod_criteria = [
        c.model_copy(
            update={
                "evaluation_instructions": "CHANGED INSTRUCTIONS: require bullet list of max 3 items."
                if c.criterion_id == "communication_quality"
                else c.evaluation_instructions
            }
        )
        for c in v1.criteria
    ]
    v2 = build_next_rubric_version(
        v1,
        name=v1.name,
        description=v1.description,
        passing_threshold=v1.passing_threshold,
        criteria=mod_criteria,
        change_note="Incompatible instruction change",
    )
    store.save_rubric_version(v2)

    res_rubric_changed = orch.handle_student_inquiry(
        query=scenarios["routine_kb"]["student_query"],
        scenario_key="routine_kb",
    )
    assert res_rubric_changed.evaluation.rubric_version == 2
    assert res_rubric_changed.evaluation.execution_source == "deterministic_fallback"


def test_developer_uat_journeys_a_through_g_end_to_end(tmp_path) -> None:
    """End-to-end programmatic Developer UAT exercising Journeys A through G."""
    store = SessionStore(tmp_path / "uat.sqlite3", seed_on_empty=True)
    cfg = load_config(env={"EDUASSIST_PUBLIC_DEMO_LOCK": "true"}, load_dotenv_file=False)
    assert cfg.is_live_allowed is False
    orch = EduAssistOrchestrator(store=store, config=cfg)
    scenarios = load_demo_scenarios()

    # Journey A — Student Support (grounded how-to -> rubric PASS -> no escalation)
    ja = orch.handle_student_inquiry(
        query=scenarios["routine_kb"]["student_query"], scenario_key="routine_kb"
    )
    assert ja.interaction.escalated is False
    assert ja.evaluation.passed is True
    assert ja.evaluation.stage_a.citation_validity_passed is True
    assert ja.evaluation.stage_a.quote_validity_passed is True

    # Journey B — Mandatory Escalation (Jordan's exam-week quiz -> simulated urgent ticket -> review backlog)
    jb = orch.handle_student_inquiry(
        query=scenarios["jordan_exam_quiz"]["student_query"], scenario_key="jordan_exam_quiz"
    )
    assert jb.interaction.escalated is True
    assert jb.interaction.ticket is not None and jb.interaction.ticket.is_simulated is True
    assert jb.interaction.ticket.priority == "urgent"

    # Journey C — SME Assessment Configuration (publish immutable v2 -> v1 historical evaluation preserved)
    v1 = store.get_active_rubric()
    v2_criteria = [
        c.model_copy(
            update={
                "weight": (
                    40
                    if c.criterion_id == "completeness"
                    else (
                        20
                        if c.criterion_id == "factual_accuracy"
                        else (
                            20
                            if c.criterion_id == "policy_adherence"
                            else (10 if c.criterion_id == "evidence_grounding" else 10)
                        )
                    )
                )
            }
        )
        for c in v1.criteria
    ]
    v2 = build_next_rubric_version(
        v1,
        name=v1.name,
        description=v1.description,
        passing_threshold=85.0,
        criteria=v2_criteria,
        change_note="UAT compatible weight & threshold shift",
    )
    store.save_rubric_version(v2)
    assert store.get_active_rubric().version == 2
    assert store.get_primary_evaluation(ja.interaction.interaction_id).rubric_version == 1

    # Journey D — Rubric Comparison (compatible recalculation works; incompatible custom criterion blocks reuse)
    hist_eval = store.get_primary_evaluation("hist-008")
    recalc, compat = recalculate_evaluation_under_rubric(
        original_eval=hist_eval,
        source_rubric=v1,
        target_rubric=v2,
        workflow_rules=store.get_workflow_rules(),
    )
    assert compat.compatible is True
    assert recalc is not None and recalc.evaluation_status == "recalculated"

    v3_criteria = [
        c.model_copy(update={"weight": 30 if c.criterion_id == "completeness" else c.weight})
        for c in v2.criteria
    ] + [
        RubricCriterion(
            criterion_id="empathy_depth",
            name="Empathy Depth",
            description="Checks calm empathy for stressed students.",
            weight=10,
            evaluation_instructions="Score 5 for genuinely empathetic language without filler.",
        )
    ]
    v3 = build_next_rubric_version(
        v2,
        name=v2.name,
        description=v2.description,
        passing_threshold=85.0,
        criteria=v3_criteria,
        change_note="Added custom criterion empathy_depth",
    )
    incompat = check_recalculation_compatibility(v1, v3)
    assert incompat.compatible is False
    assert any("empathy_depth" in r for r in incompat.incompatibility_reasons)

    # Journey E — Human Review (original AI response immutable; separate disposition & evaluator agreement)
    rev = HumanReviewRecord(
        interaction_id=jb.interaction.interaction_id,
        evaluation_id=jb.evaluation.evaluation_id,
        reviewer_name="UAT Reviewer",
        response_disposition="approved",
        evaluator_agreement="agree",
        notes="Proper SAFE-03 escalation and KB-005 guidance.",
    )
    store.save_human_review(rev)
    assert store.get_interaction(jb.interaction.interaction_id).response_text == jb.interaction.response_text

    # Journey F — Product Intelligence (detect clusters -> promote RICE opportunity)
    pi_session = compute_product_intelligence(store, data_source_tier="recorded_session")
    assert pi_session.total_analyzed == 2
    assert len(pi_session.suggested_clusters) >= 1
    opp = ProductOpportunity(
        title="Exam-Week Live Submission Heartbeat",
        problem_statement="Students face frozen quiz submits without server receipt confirmation.",
        supporting_evidence=f"Observed in {jb.interaction.interaction_id}",
        observed_frequency=1,
        estimated_reach=8,
        estimated_impact=3.0,
        estimated_confidence=0.85,
        estimated_effort=3.0,
        proposed_metric="Reduction in frozen-quiz escalations",
    )
    store.save_opportunity(opp)
    assert opp.rice_score == 6.8

    # Journey G — Operational Analytics (strict separation, denominators, cost attribution, backlog cleared)
    an_session = compute_operational_analytics(store, data_source_tier="recorded_session")
    an_seeded = compute_operational_analytics(store, data_source_tier="seeded_demo_history")
    assert an_session.inquiry_volume == 2
    assert an_seeded.inquiry_volume == 12
    assert an_session.review_backlog_count == 0
    assert an_session.evaluator_agreement_rate.rate == 1.0
    # Stage 6 (F-08): replayed recorded traces incur no new spend; their original Stage 4 cost is reported
    # separately as historical telemetry. (Superseded Stage 4 expectation: session cost > 0.)
    assert an_session.total_estimated_cost_usd == 0.0
    assert an_session.total_input_tokens == 0 and an_session.total_output_tokens == 0
    assert an_session.replayed_interaction_count == 2
    assert an_session.replayed_historical_cost_usd > 0.0


def test_offline_rescoring_of_frozen_stage4_heldout_report_requires_zero_api_calls() -> None:
    heldout_path = EVALS_DIR / "reports" / "stage4_heldout.json"
    assert heldout_path.exists()
    rescored = rescore_saved_report(heldout_path)
    assert rescored["dataset_a_summary"]["total_cases"] == 30
    assert rescored["dataset_b_summary"]["total_cases"] == 25
    assert rescored["dataset_b_summary"]["layered_performance"]["3_final_hybrid_assessment"]["pass_fail_accuracy"] == 1.0
