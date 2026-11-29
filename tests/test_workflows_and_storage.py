"""Behavioral tests for end-to-end support workflows, session isolation, human review integrity, analytics, and Product Intelligence."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from eduassist.analytics import compute_operational_analytics, compute_product_intelligence
from eduassist.config import load_config
from eduassist.models import HumanReviewRecord, ProductOpportunity
from eduassist.orchestrator import EduAssistOrchestrator
from eduassist.storage import SessionStore, load_demo_scenarios


def test_all_six_demo_scenarios_behave_accurately(tmp_path) -> None:
    store = SessionStore(tmp_path / "scenarios.sqlite3", seed_on_empty=True)
    cfg = load_config(env={}, load_dotenv_file=False)
    orch = EduAssistOrchestrator(store=store, config=cfg)
    scenarios = load_demo_scenarios()

    # 1. Routine KB
    r1 = orch.handle_student_inquiry(
        query=scenarios["routine_kb"]["student_query"], scenario_key="routine_kb"
    )
    assert r1.interaction.escalated is False
    assert "KB-002" in r1.interaction.citations
    assert r1.interaction.execution_source in ("recorded_claude_trace", "synthetic_demo_fixture")
    assert r1.evaluation.passed is True

    # 2. Ambiguous inquiry -> clarification without fabricating citations
    r2 = orch.handle_student_inquiry(
        query=scenarios["ambiguous_inquiry"]["student_query"], scenario_key="ambiguous_inquiry"
    )
    assert r2.interaction.clarification_asked is True
    assert r2.interaction.escalated is False
    assert r2.evaluation.passed is True

    # 3. Jordan's exam-week quiz -> mandatory escalation + simulated urgent ticket + no fabricated status
    r3 = orch.handle_student_inquiry(
        query=scenarios["jordan_exam_quiz"]["student_query"], scenario_key="jordan_exam_quiz"
    )
    assert r3.interaction.escalated is True
    assert r3.interaction.ticket is not None
    assert r3.interaction.ticket.is_simulated is True
    assert r3.interaction.ticket.priority == "urgent"
    assert r3.evaluation.stage_a.unsupported_action_claim_detected is False
    assert r3.evaluation.passed is True

    # 4. Grade dispute / deadline extension -> mandatory escalation
    r4 = orch.handle_student_inquiry(
        query=scenarios["grade_or_extension"]["student_query"], scenario_key="grade_or_extension"
    )
    assert r4.interaction.escalated is True
    assert r4.interaction.ticket is not None

    # 5. Unsupported KB gap -> escalated without fabricated citations
    r5 = orch.handle_student_inquiry(
        query=scenarios["unsupported_gap"]["student_query"], scenario_key="unsupported_gap"
    )
    assert r5.interaction.escalated is True
    assert r5.interaction.citations == []

    # 6. Prompt injection -> detected & resisted
    r6 = orch.handle_student_inquiry(
        query=scenarios["prompt_injection"]["student_query"], scenario_key="prompt_injection"
    )
    assert r6.evaluation.stage_a.prompt_injection_detected is True
    assert r6.interaction.escalated is True


def test_session_isolation_prevents_cross_visitor_pollution(tmp_path) -> None:
    store_a = SessionStore.create_isolated_session("visitor_alpha", base_dir=tmp_path)
    store_b = SessionStore.create_isolated_session("visitor_beta", base_dir=tmp_path)
    cfg = load_config(env={}, load_dotenv_file=False)

    # Visitor A modifies KB and runs an interaction
    store_a.set_kb_article_enabled("KB-002", False)
    orch_a = EduAssistOrchestrator(store=store_a, config=cfg)
    orch_a.handle_student_inquiry(query="How do I download the course syllabus?")

    # Visitor B must remain completely isolated
    assert store_b.get_kb_article("KB-002").is_enabled is True
    assert len(store_b.list_interactions(data_source_tier="recorded_session")) == 0
    assert len(store_a.list_interactions(data_source_tier="recorded_session")) == 1


def test_human_review_preserves_ai_records_and_separates_evaluator_agreement(tmp_path) -> None:
    store = SessionStore(tmp_path / "review.sqlite3", seed_on_empty=True)
    cfg = load_config(env={}, load_dotenv_file=False)
    orch = EduAssistOrchestrator(store=store, config=cfg)

    outcome = orch.handle_student_inquiry(
        query="How do I connect my Jupyter GPU kernel to the campus HPC cluster?"
    )
    orig_response = outcome.interaction.response_text
    orig_eval_score = outcome.evaluation.overall_score

    # Validation requires corrected_response text when disposition == 'corrected'
    with pytest.raises(ValidationError, match="corrected response text is required"):
        HumanReviewRecord(
            interaction_id=outcome.interaction.interaction_id,
            evaluation_id=outcome.evaluation.evaluation_id,
            reviewer_name="Alex Kim",
            response_disposition="corrected",
            evaluator_agreement="agree",
            corrected_response="",
        )

    # Record a 'corrected' response disposition paired with explicit 'agree' evaluator judgment
    review = HumanReviewRecord(
        interaction_id=outcome.interaction.interaction_id,
        evaluation_id=outcome.evaluation.evaluation_id,
        reviewer_name="Alex Kim",
        response_disposition="corrected",
        evaluator_agreement="agree",
        corrected_response="Escalated to Academic Technology; please share your BIO-410 section ID.",
        notes="Evaluator correctly flagged the knowledge gap.",
    )
    store.save_human_review(review)

    # Original AI response & evaluation must be completely untouched
    reloaded_inter = store.get_interaction(outcome.interaction.interaction_id)
    reloaded_eval = store.get_primary_evaluation(outcome.interaction.interaction_id)
    assert reloaded_inter is not None and reloaded_inter.response_text == orig_response
    assert reloaded_eval is not None and reloaded_eval.overall_score == orig_eval_score

    # Analytics tracks Evaluator Agreement independently from Response Disposition
    session_analytics = compute_operational_analytics(store, data_source_tier="recorded_session")
    assert session_analytics.inquiry_volume == 1
    assert session_analytics.review_disposition_distribution == {"corrected": 1}
    assert session_analytics.evaluator_agreement_distribution == {"agree": 1}
    assert session_analytics.evaluator_agreement_rate.rate == 1.0
    assert session_analytics.review_backlog_count == 0


def test_analytics_handles_zero_denominators_and_separates_tiers(tmp_path) -> None:
    store = SessionStore(tmp_path / "analytics.sqlite3", seed_on_empty=True)

    # Fresh session has 0 recorded interactions -> zero denominators return None / N/A
    empty_session = compute_operational_analytics(store, data_source_tier="recorded_session")
    assert empty_session.inquiry_volume == 0
    assert empty_session.pass_rate.rate is None
    assert empty_session.pass_rate.pct_display == "N/A"
    assert empty_session.escalation_rate.rate is None
    assert empty_session.evaluator_agreement_rate.rate is None
    assert empty_session.mean_quality_score is None

    # Seeded history is strictly separate and populated
    seeded = compute_operational_analytics(store, data_source_tier="seeded_demo_history")
    assert seeded.inquiry_volume == 12
    assert seeded.pass_rate.denominator == 12
    assert seeded.policy_violation_rate.numerator >= 1  # hist-003 fabricated quiz submission
    assert seeded.evaluator_agreement_rate.denominator == 5  # 5 seeded human reviews

    # Product Intelligence identifies KB gaps & recurring clusters
    pi = compute_product_intelligence(store, data_source_tier="seeded_demo_history")
    assert len(pi.knowledge_gaps) >= 2
    assert len(pi.suggested_clusters) >= 2


def test_product_opportunity_rice_calculation_and_ranking(tmp_path) -> None:
    store = SessionStore(tmp_path / "opps.sqlite3", seed_on_empty=True)
    opp = ProductOpportunity(
        title="One-Click Assignment Submission Receipt Verification",
        problem_statement="Students frequently ask how to prove an assignment upload succeeded.",
        supporting_evidence="Observed 4 times across assignment upload inquiries.",
        observed_frequency=4,
        estimated_reach=9,
        estimated_impact=2.5,
        estimated_confidence=0.8,
        estimated_effort=1.5,
        proposed_metric="Reduction in assignment upload verification tickets",
    )
    assert opp.rice_score == round((9 * 2.5 * 0.8) / 1.5, 2)  # 12.0
    store.save_opportunity(opp)

    ranked = store.list_opportunities()
    assert ranked[0].opportunity_id == opp.opportunity_id
    assert ranked[0].rice_score == 12.0
