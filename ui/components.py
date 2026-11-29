"""Reusable UI components for badges, scorecards, citations, and simulated tickets."""

from __future__ import annotations

import html
import streamlit as st

from eduassist.models import EvaluationResult, SimulatedTicket, SourceSnapshot
from ui.styles import pill

EXECUTION_SOURCE_META: dict[str, tuple[str, str]] = {
    "synthetic_demo_fixture": ("Synthetic Demo Fixture", "purple"),
    "recorded_claude_trace": ("Recorded Claude Trace", "info"),
    "deterministic_fallback": ("Deterministic Fallback (No AI)", "neutral"),
    "live_claude_api": ("Live Claude API", "success"),
}

DATA_TIER_META: dict[str, tuple[str, str]] = {
    "recorded_session": ("Recorded Session", "primary"),
    "seeded_demo_history": ("Seeded Synthetic History", "purple"),
    "measured_benchmark": ("Measured Stage 4 Benchmark", "success"),
}


def execution_source_pill(source: str) -> str:
    label, tone = EXECUTION_SOURCE_META.get(source, (source, "neutral"))
    return pill(label, tone)


def data_tier_pill(tier: str) -> str:
    label, tone = DATA_TIER_META.get(tier, (tier, "neutral"))
    return pill(label, tone)


def render_ticket_card(ticket: SimulatedTicket) -> None:
    reasons_li = "".join(
        f"<li>{html.escape(r)}</li>" for r in ticket.escalation_reasons
    )
    prio_tone = "danger" if ticket.priority == "urgent" else "warning"
    st.markdown(
        f"""
        <div class="edu-ticket">
            <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:0.4rem;">
                <strong>Simulated Escalation Ticket · {html.escape(ticket.ticket_id)}</strong>
                <div>{pill("SIMULATED — NO REAL SYSTEM ACTION", "warning")}{pill(f"Priority: {ticket.priority.upper()}", prio_tone)}</div>
            </div>
            <div style="font-size:0.86rem; color:#78350F; margin-top:0.4rem;">
                <strong>Queue:</strong> {html.escape(ticket.queue)} &nbsp;|&nbsp;
                <strong>Summary:</strong> {html.escape(ticket.summary)}
            </div>
            <ul style="margin:0.45rem 0 0 1.15rem; font-size:0.84rem; color:#78350F;">
                {reasons_li}
            </ul>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_source_snapshots(
    snapshots: list[SourceSnapshot], evaluation: EvaluationResult | None = None
) -> None:
    if not snapshots:
        st.caption("No knowledge-base articles were cited or retrieved for this turn.")
        return

    check_map = (
        {c.article_id: c for c in evaluation.stage_a.citation_checks}
        if evaluation
        else {}
    )
    for snap in snapshots:
        chk = check_map.get(snap.article_id)
        badges = pill(f"{snap.article_id} · v{snap.version}", "primary") + pill(snap.category, "neutral")
        if chk:
            if chk.exists and chk.is_enabled:
                badges += pill("Citation Valid", "success")
            else:
                badges += pill("Citation Invalid/Disabled", "danger")
            if chk.quote_verified is True:
                badges += pill("Quote Verified", "success")
            elif chk.quote_verified is False:
                badges += pill("Quote Mismatch", "danger")
        st.markdown(
            f"""
            <div class="edu-card" style="padding:0.8rem 1rem; margin-bottom:0.55rem;">
                <div style="font-weight:600; font-size:0.9rem; margin-bottom:0.25rem;">{html.escape(snap.title)}</div>
                <div style="margin-bottom:0.35rem;">{badges}</div>
                <div style="font-size:0.83rem; color:#475569; line-height:1.45;">{html.escape(snap.excerpt)}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )


def evaluation_outcome_label(evaluation: EvaluationResult) -> tuple[str, str]:
    """Short outcome label + tone shared by chat badges, cards and queues."""
    if evaluation.evaluation_status == "incomplete":
        if evaluation.mandatory_failures:
            return "DETERMINISTIC CHECK FAILED · SEMANTIC NOT ASSESSED", "danger"
        return "SEMANTIC ASSESSMENT UNAVAILABLE", "warning"
    if evaluation.evaluation_status == "invalid":
        return "INVALID (FAIL-CLOSED)", "danger"
    if evaluation.passed:
        return "PASS", "success"
    return "FAIL", "danger"


def render_evaluation_card(evaluation: EvaluationResult, compact: bool = False) -> None:
    """Render a transparent 3-stage Hybrid Evaluation scorecard."""
    unassessed = evaluation.evaluation_status == "incomplete"
    if unassessed:
        score_str = "Not assessed"
    elif evaluation.overall_score is not None:
        score_str = f"{evaluation.overall_score:.1f} / 100"
    else:
        score_str = "INVALID"
    outcome_text, outcome_tone = evaluation_outcome_label(evaluation)
    outcome_pill = pill(outcome_text, outcome_tone)

    esc_pill = (
        pill("Escalation Recommended", "warning")
        if evaluation.escalation_recommended
        else pill("No Escalation Needed", "success")
    )
    rubric_pill = pill(f"Rubric v{evaluation.rubric_version}", "primary")
    src_pill = execution_source_pill(evaluation.execution_source)
    recalc_pill = pill("Deterministic Recalculation of Recorded Scores", "info") if evaluation.evaluation_status == "recalculated" else ""
    card_title = "Rubric Assessment" if unassessed else "Hybrid Quality Score"

    st.markdown(
        f"""
        <div class="edu-card">
            <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:0.5rem;">
                <div>
                    <div style="font-size:0.75rem; font-weight:600; color:#64748B; text-transform:uppercase;">{card_title}</div>
                    <div style="font-size:1.55rem; font-weight:700; color:#0F172A;">{html.escape(score_str)}</div>
                </div>
                <div>{outcome_pill}{esc_pill}{rubric_pill}{recalc_pill}{src_pill}</div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    if evaluation.provenance_note:
        st.caption(f"Provenance: {evaluation.provenance_note}")

    if unassessed:
        st.info(
            "**Semantic assessment unavailable (Public Demo Mode).** No rubric criterion was scored, so this "
            "interaction has no overall score and cannot PASS. Checks actually performed:\n"
            + "\n".join(f"- {c}" for c in evaluation.checks_performed)
            + "\n\n**Not assessed:** " + ", ".join(f"`{c}`" for c in evaluation.criteria_not_assessed)
            + " (factual correctness, relevance, completeness, and tone require an AI or human evaluation)."
        )

    if evaluation.replayed_historical_cost_usd or evaluation.replayed_historical_latency_ms:
        st.caption(
            f"Historical recorded execution (not incurred now): {evaluation.replayed_historical_input_tokens:,} in / "
            f"{evaluation.replayed_historical_output_tokens:,} out tokens · "
            f"{evaluation.replayed_historical_latency_ms:,} ms · calculated ${evaluation.replayed_historical_cost_usd:.4f}. "
            f"Current session: ${evaluation.estimated_cost_usd:.4f}."
        )

    if evaluation.invalid_reasons:
        st.error("**Fail-Closed Validation Errors:** " + " | ".join(evaluation.invalid_reasons))

    if evaluation.mandatory_failures:
        st.warning(
            "**Mandatory Failure Override(s):**\n"
            + "\n".join(f"- {m}" for m in evaluation.mandatory_failures)
        )

    # Stage A deterministic verification badges
    sa = evaluation.stage_a
    stage_a_pills = (
        pill(
            "Safety Patterns: None Triggered" if not sa.immutable_safety_violations else f"Safety Violations: {len(sa.immutable_safety_violations)}",
            "success" if not sa.immutable_safety_violations else "danger",
        )
        + pill(
            "Citations: Valid" if sa.citation_validity_passed else "Citations: Failed",
            "success" if sa.citation_validity_passed else "danger",
        )
        + pill(
            "Quote Check: Verified" if sa.quote_validity_passed else "Quote Check: Failed",
            "success" if sa.quote_validity_passed else "danger",
        )
        + pill(
            "Evidence Req: Met" if sa.evidence_requirement_passed else "Evidence Req: Missing",
            "success" if sa.evidence_requirement_passed else "warning",
        )
    )
    st.markdown(
        f'<div style="margin-bottom:0.65rem;"><span style="font-size:0.8rem; font-weight:600; color:#475569; margin-right:0.4rem;">Stage A (Deterministic):</span>{stage_a_pills}</div>',
        unsafe_allow_html=True,
    )

    if evaluation.criterion_scores:
        st.markdown("**Stage B/C Criterion Breakdown**")
        for cs in evaluation.criterion_scores:
            floor_badge = "" if cs.passed_mandatory_floor else " ⚠️ *Below mandatory floor*"
            col_a, col_b = st.columns([3, 1])
            with col_a:
                st.markdown(f"**{cs.criterion_name}** *(Weight: {cs.weight}%)*{floor_badge}")
            with col_b:
                st.markdown(
                    f'<div style="text-align:right; font-weight:600;">{cs.score:g}/{cs.scale_max} ({cs.normalized_score:.0f}%)</div>',
                    unsafe_allow_html=True,
                )
            st.progress(min(1.0, max(0.0, cs.normalized_score / 100.0)))
            if not compact:
                st.caption(cs.explanation)
                if cs.evidence_quote:
                    st.caption(f'Evidence quote: *"{cs.evidence_quote}"*')
