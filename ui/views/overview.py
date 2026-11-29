"""View 1: Overview & Guided Demo."""

from __future__ import annotations

import streamlit as st

from eduassist.analytics import compute_operational_analytics
from eduassist.config import AppConfig
from eduassist.storage import SessionStore
from ui.styles import pill, render_kpi_card


def render_overview(
    store: SessionStore,
    config: AppConfig,
    navigate_to: callable,
) -> None:
    mode_badge = (
        pill("Live Claude API Mode (Opt-In)", "success")
        if config.is_live_allowed
        else pill("Public Demo Mode · Zero Paid API Calls", "primary")
    )
    st.markdown(
        f"""
        <div class="edu-hero">
            <div style="margin-bottom:0.55rem;">
                {mode_badge}
                {pill("Synthetic Data Only · Fictional Northstar Learning", "info")}
            </div>
            <h1>EduAssist AI — Learning Support &amp; Quality Intelligence Platform</h1>
            <p>
                End-to-end AI product platform combining citation-checked student support, fixed pattern-based safety policies,
                no-code SME assessment rubric versioning, three-stage hybrid AI evaluation, immutable human review, and product intelligence.
            </p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    if config.config_warnings:
        st.warning("**Configuration Notice:** " + " ".join(config.config_warnings))

    active_rubric = store.get_active_rubric()
    kb_all = store.list_kb_articles(include_disabled=True)
    kb_active = [a for a in kb_all if a.is_enabled]
    seeded_stats = compute_operational_analytics(store, data_source_tier="seeded_demo_history")
    session_stats = compute_operational_analytics(store, data_source_tier="recorded_session")
    opps = store.list_opportunities()

    c1, c2, c3, c4, c5 = st.columns(5)
    with c1:
        render_kpi_card("Active Rubric", f"v{active_rubric.version}", f"{len(active_rubric.criteria)} criteria · Pass ≥ {active_rubric.passing_threshold:.0f}")
    with c2:
        render_kpi_card("Knowledge Base", f"{len(kb_active)}/{len(kb_all)}", "Active synthetic policy articles")
    with c3:
        render_kpi_card("Session Inquiries", str(session_stats.inquiry_volume), "Recorded in your isolated session")
    with c4:
        total_backlog = seeded_stats.review_backlog_count + session_stats.review_backlog_count
        render_kpi_card("Open Review Queue", str(total_backlog), f"{session_stats.review_backlog_count} session · {seeded_stats.review_backlog_count} seeded demo")
    with c5:
        render_kpi_card("Product Opportunities", str(len(opps)), "RICE-prioritized backlog items")

    st.markdown("### Guided Role Walkthroughs")
    st.caption("Explore all four product personas in one unified, session-isolated workspace—edits you make stay isolated to your browser session.")

    r1c1, r1c2 = st.columns(2)
    with r1c1:
        st.markdown(
            """
            <div class="edu-card">
                <div style="font-weight:700; font-size:1.02rem; margin-bottom:0.3rem;">1. Student — Grounded Support &amp; Urgent Escalation</div>
                <p style="font-size:0.88rem; color:#475569; margin-bottom:0.5rem;">
                    Test 6 preconfigured scenarios—including Jordan's 10:52pm exam-week frozen quiz, routine PDF upload help,
                    simulated password reset, grade dispute, knowledge gap, and prompt injection—or type your own question.
                </p>
            </div>
            """,
            unsafe_allow_html=True,
        )
        if st.button("Open Student Support Assistant →", key="nav_from_ov_support", type="primary", use_container_width=True):
            navigate_to("Student Support Assistant")

        st.markdown(
            """
            <div class="edu-card" style="margin-top:0.85rem;">
                <div style="font-weight:700; font-size:1.02rem; margin-bottom:0.3rem;">3. Support Specialist — Human Review Queue</div>
                <p style="font-size:0.88rem; color:#475569; margin-bottom:0.5rem;">
                    Inspect escalated or failed responses alongside source snapshots and criterion scores. Approve, reject, or record
                    a corrected response—and record an explicit <strong>Evaluator Agreement</strong> judgment separately.
                </p>
            </div>
            """,
            unsafe_allow_html=True,
        )
        if st.button("Open Human Review Queue →", key="nav_from_ov_review", use_container_width=True):
            navigate_to("Human Review Queue")

    with r1c2:
        st.markdown(
            """
            <div class="edu-card">
                <div style="font-weight:700; font-size:1.02rem; margin-bottom:0.3rem;">2. SME / Quality Lead — Rubric &amp; Workflow Studio</div>
                <p style="font-size:0.88rem; color:#475569; margin-bottom:0.5rem;">
                    Modify criterion weights, passing thresholds, and mandatory-fail floors—or add custom criteria—without editing code.
                    Publish immutable versions and compare how changes impact historical evaluations.
                </p>
            </div>
            """,
            unsafe_allow_html=True,
        )
        if st.button("Open Rubric & Workflow Studio →", key="nav_from_ov_studio", type="primary", use_container_width=True):
            navigate_to("Rubric & Workflow Studio")

        st.markdown(
            """
            <div class="edu-card" style="margin-top:0.85rem;">
                <div style="font-weight:700; font-size:1.02rem; margin-bottom:0.3rem;">4. Product Manager — Quality &amp; Product Intelligence</div>
                <p style="font-size:0.88rem; color:#475569; margin-bottom:0.5rem;">
                    Track strictly separated quality metrics, detect recurring student friction and KB gaps, and promote
                    evidence-backed issues into RICE-prioritized product opportunities.
                </p>
            </div>
            """,
            unsafe_allow_html=True,
        )
        if st.button("Open Quality & Product Intelligence →", key="nav_from_ov_intel", use_container_width=True):
            navigate_to("Quality & Product Intelligence")

    st.markdown("### Transparency & Responsible AI Boundaries")
    t1, t2, t3 = st.columns(3)
    with t1:
        st.markdown(
            """
            <div class="edu-card">
                <strong>Execution Provenance</strong><br/>
                <span style="font-size:0.85rem; color:#475569;">
                Every output is badged as <em>Recorded Claude Trace</em> (replayed Stage 4 evidence, $0 now), <em>Synthetic Demo Fixture</em>,
                <em>Deterministic Fallback (No AI)</em>, or <em>Live Claude API</em>. Custom questions in Public Demo Mode receive deterministic
                checks only and are marked <em>Semantic Assessment Unavailable</em> rather than scored.
                </span>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with t2:
        st.markdown(
            """
            <div class="edu-card">
                <strong>Fixed Safety Policies vs. Configurable Rules</strong><br/>
                <span style="font-size:0.85rem; color:#475569;">
                Seven safety policies (grades, deadline extensions, submission-status fabrication, account mutations,
                distress, prompt injection, other students' records) cannot be switched off via rubric weights or workflow toggles.
                Detection is pattern-based and not exhaustive; human review is the backstop.
                </span>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with t3:
        st.markdown(
            """
            <div class="edu-card">
                <strong>Synthetic Portfolio Scope</strong><br/>
                <span style="font-size:0.85rem; color:#475569;">
                All policies, tickets, and student records are fictional (<em>Northstar Online Learning</em>).
                No real student data, live LMS integrations, actual password resets, or FERPA certifications are claimed.
                </span>
            </div>
            """,
            unsafe_allow_html=True,
        )
