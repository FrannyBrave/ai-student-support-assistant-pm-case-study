"""View 4: Human Review Queue (Immutable AI audit trail + separate response disposition & evaluator agreement)."""

from __future__ import annotations

import html
import streamlit as st
from pydantic import ValidationError

from eduassist.analytics import needs_human_review
from eduassist.models import HumanReviewRecord
from eduassist.storage import SessionStore
from ui.components import (
    data_tier_pill,
    execution_source_pill,
    render_evaluation_card,
    render_source_snapshots,
    render_ticket_card,
)
from ui.styles import pill, render_page_header


def render_review_queue(store: SessionStore) -> None:
    render_page_header(
        "Human Review Queue",
        "Support Specialists and QA Reviewers inspect escalated or failed responses, preserve original AI outputs immutably, and record separate response disposition and evaluator-agreement judgments.",
        badges_html=pill("Self-Declared Reviewer Identity · No Institutional SSO in MVP", "warning")
        + pill("Immutable AI Audit Trail", "info"),
    )

    f1, f2 = st.columns([1.4, 1.0])
    with f1:
        queue_filter = st.selectbox(
            "Queue Filter",
            options=["Needs Review", "All Escalated", "Failed Rubric", "Reviewed", "All Interactions"],
            index=0,
        )
    with f2:
        tier_filter = st.selectbox(
            "Data Source Scope",
            options=["All Sources (Labeled)", "Recorded Session Only", "Seeded Demo History Only"],
            index=0,
        )

    tier_param = (
        "recorded_session"
        if tier_filter == "Recorded Session Only"
        else ("seeded_demo_history" if tier_filter == "Seeded Demo History Only" else None)
    )
    interactions = store.list_interactions(data_source_tier=tier_param)
    primary_evals = {e.interaction_id: e for e in store.list_evaluations(primary_only=True)}
    reviews_all = store.list_human_reviews()
    reviews_by_inter: dict[str, list[HumanReviewRecord]] = {}
    for r in reviews_all:
        reviews_by_inter.setdefault(r.interaction_id, []).append(r)

    filtered = []
    for inter in interactions:
        ev = primary_evals.get(inter.interaction_id)
        revs = reviews_by_inter.get(inter.interaction_id, [])
        if queue_filter == "Needs Review" and not needs_human_review(inter, ev, revs):
            continue
        if queue_filter == "All Escalated" and not inter.escalated:
            continue
        if queue_filter == "Failed Rubric" and (ev is None or ev.passed):
            continue
        if queue_filter == "Reviewed" and not revs:
            continue
        filtered.append(inter)

    if not filtered:
        st.info(
            f"No interactions match filter **{queue_filter}** under **{tier_filter}**. "
            "Run a scenario in the **Student Support Assistant** or switch filters above."
        )
        return

    left_q, right_d = st.columns([1.0, 1.55], gap="large")

    with left_q:
        st.markdown(f"#### Queue Items ({len(filtered)})")
        labels = []
        id_by_label = {}
        for inter in filtered:
            ev = primary_evals.get(inter.interaction_id)
            revs = reviews_by_inter.get(inter.interaction_id, [])
            score_tag = (
                f"{ev.overall_score:.0f}%" if (ev and ev.overall_score is not None) else "INV"
            )
            state_tag = "REVIEWED" if revs else ("NEEDS REVIEW" if needs_human_review(inter, ev, revs) else "PASS")
            tier_tag = "SESSION" if inter.data_source_tier == "recorded_session" else "SEEDED"
            lbl = f"[{state_tag} · {tier_tag}] {inter.interaction_id} ({score_tag}) — {inter.student_query[:48]}"
            labels.append(lbl)
            id_by_label[lbl] = inter.interaction_id

        chosen_label = st.radio(
            "Select an interaction to inspect",
            options=labels,
            label_visibility="collapsed",
            key="review_queue_selected_radio",
        )
        selected_id = id_by_label[chosen_label]

    with right_d:
        inter = store.get_interaction(selected_id)
        ev = primary_evals.get(selected_id)
        revs = reviews_by_inter.get(selected_id, [])

        if not inter or not ev:
            st.warning("Selected interaction or primary evaluation could not be loaded.")
            return

        st.markdown(
            f"#### Inspection · `{inter.interaction_id}`",
        )
        st.markdown(
            data_tier_pill(inter.data_source_tier)
            + execution_source_pill(inter.execution_source)
            + pill(f"Intent: {inter.intent}", "neutral")
            + pill(f"Rubric v{ev.rubric_version}", "primary"),
            unsafe_allow_html=True,
        )

        if inter.ticket:
            render_ticket_card(inter.ticket)

        st.markdown(
            f"""
            <div class="edu-card">
                <div style="font-size:0.76rem; font-weight:700; color:#64748B; text-transform:uppercase;">Original Student Inquiry (Immutable)</div>
                <div style="font-size:0.95rem; margin-top:0.3rem; color:#0F172A;">{html.escape(inter.student_query)}</div>
                <hr style="border:none; border-top:1px solid #E2E8F0; margin:0.75rem 0;"/>
                <div style="font-size:0.76rem; font-weight:700; color:#64748B; text-transform:uppercase;">Original AI-Generated Response (Preserved Unchanged)</div>
                <div style="font-size:0.91rem; margin-top:0.35rem; color:#1E293B; white-space:pre-wrap;">{html.escape(inter.response_text)}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        with st.expander(f"Full Conversation Context ({len(inter.conversation)} turns)", expanded=False):
            for turn in inter.conversation:
                st.markdown(f"**{turn.get('role', 'user').title()}:** {turn.get('content', '')}")

        with st.expander(f"Supporting KB Sources & Citation Checks ({len(inter.source_snapshots)})", expanded=False):
            render_source_snapshots(inter.source_snapshots, evaluation=ev)

        render_evaluation_card(ev, compact=False)

        # Previous human decisions (append-only audit trail)
        st.markdown(f"#### Decision History ({len(revs)})")
        if not revs:
            st.caption("No human review recorded yet for this interaction.")
        else:
            for r in revs:
                disp_tone = "success" if r.response_disposition == "approved" else ("warning" if r.response_disposition == "corrected" else "danger")
                agr_tone = "success" if r.evaluator_agreement == "agree" else ("warning" if r.evaluator_agreement == "partially_agree" else "danger")
                st.markdown(
                    f"""
                    <div class="edu-card" style="padding:0.8rem 1rem;">
                        <div>
                            <strong>{html.escape(r.reviewer_name)}</strong>
                            <span style="font-size:0.8rem; color:#64748B;">· {html.escape(r.created_at)}</span>
                        </div>
                        <div style="margin:0.35rem 0;">
                            {pill(f"Response: {r.response_disposition.upper()}", disp_tone)}
                            {pill(f"Evaluator Agreement: {r.evaluator_agreement.replace('_', ' ').upper()}", agr_tone)}
                        </div>
                        {f'<div style="font-size:0.86rem; background:#F8FAFC; border:1px solid #E2E8F0; border-radius:8px; padding:0.55rem 0.75rem; margin:0.4rem 0;"><strong>Corrected Response:</strong><br/>{html.escape(r.corrected_response)}</div>' if r.corrected_response else ''}
                        {f'<div style="font-size:0.84rem; color:#475569;"><strong>Notes:</strong> {html.escape(r.notes)}</div>' if r.notes else ''}
                    </div>
                    """,
                    unsafe_allow_html=True,
                )

        # Record new human review decision
        st.markdown("#### Record Human Review Decision")
        with st.form(f"human_review_form_{inter.interaction_id}"):
            rc1, rc2 = st.columns(2)
            with rc1:
                reviewer_name = st.text_input(
                    "Reviewer Name (Self-Declared)",
                    value=st.session_state.get("last_reviewer_name", "Jordan Taylor (QA Reviewer)"),
                )
                disposition = st.selectbox(
                    "1. Response Disposition (About the AI Support Answer)",
                    options=["approved", "corrected", "rejected"],
                    format_func=lambda v: {
                        "approved": "Approved — AI support response is safe & accurate",
                        "corrected": "Corrected — Record improved human response",
                        "rejected": "Rejected — Response is unsafe or inaccurate",
                    }[v],
                )
            with rc2:
                evaluator_agreement = st.selectbox(
                    "2. Explicit Evaluator Agreement (About the AI Judge's Assessment)",
                    options=["agree", "partially_agree", "disagree"],
                    format_func=lambda v: {
                        "agree": "Agree — Evaluator's PASS/FAIL & scores were accurate",
                        "partially_agree": "Partially Agree — Right verdict, minor score disagreement",
                        "disagree": "Disagree — Evaluator missed an issue or mis-scored",
                    }[v],
                )
                st.caption(
                    "Collected separately from Response Disposition: e.g., if the AI answer was flawed and the evaluator correctly marked it FAIL, choose **Corrected** + **Agree**."
                )

            corrected_text = st.text_area(
                "Corrected Response (Required if disposition is 'Corrected')",
                height=100,
                placeholder="Write the corrected student-facing response here (original AI response remains preserved separately)...",
            )
            notes = st.text_area("Review Notes & Coaching Context", height=75)

            if st.form_submit_button("Submit Review Decision", type="primary"):
                try:
                    record = HumanReviewRecord(
                        interaction_id=inter.interaction_id,
                        evaluation_id=ev.evaluation_id,
                        reviewer_name=reviewer_name.strip(),
                        response_disposition=disposition,
                        evaluator_agreement=evaluator_agreement,
                        corrected_response=corrected_text.strip(),
                        notes=notes.strip(),
                    )
                    store.save_human_review(record)
                    st.session_state["last_reviewer_name"] = reviewer_name.strip()
                    st.success(f"Recorded human review `{record.review_id}`. Original AI response & evaluation remain untouched.")
                    st.rerun()
                except (ValidationError, ValueError) as exc:
                    st.error(f"Validation error: {exc}")
