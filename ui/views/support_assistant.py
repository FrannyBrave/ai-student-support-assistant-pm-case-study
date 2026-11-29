"""View 2: Student Support Assistant (Interactive chat, 6 demo scenarios, live grounding & assessment inspector)."""

from __future__ import annotations

import streamlit as st

from eduassist.config import AppConfig
from eduassist.orchestrator import EduAssistOrchestrator
from eduassist.storage import SessionStore, load_demo_scenarios
from ui.components import (
    evaluation_outcome_label,
    execution_source_pill,
    render_evaluation_card,
    render_source_snapshots,
    render_ticket_card,
)
from ui.styles import pill, render_page_header


def render_support_assistant(
    store: SessionStore,
    config: AppConfig,
    orchestrator: EduAssistOrchestrator,
) -> None:
    mode_pill = (
        pill("Live Claude API Mode", "success")
        if config.is_live_allowed
        else pill("Public Demo Mode · Recorded Traces, Fixtures & Deterministic Checks · No AI Calls", "primary")
    )
    render_page_header(
        "Student Support Assistant",
        "Interactive student support for fictional Northstar Learning with citation checks, pattern-based safety escalation, and transparent 3-stage quality assessment. "
        "In Public Demo Mode, the 6 scenarios replay recorded Claude executions; custom questions use deterministic templates and are not semantically scored.",
        badges_html=mode_pill + pill(f"Active Rubric: v{store.get_active_rubric().version}", "info"),
    )

    if "chat_messages" not in st.session_state:
        st.session_state["chat_messages"] = []
    if "latest_interaction_id" not in st.session_state:
        st.session_state["latest_interaction_id"] = None
    if "latest_eval_id" not in st.session_state:
        st.session_state["latest_eval_id"] = None

    scenarios = load_demo_scenarios()

    # Preconfigured 6-scenario quick-launch bar
    with st.expander("Preconfigured Demonstration Scenarios (Click any scenario to run)", expanded=True):
        cols = st.columns(3)
        ordered_keys = [
            "routine_kb",
            "ambiguous_inquiry",
            "jordan_exam_quiz",
            "grade_or_extension",
            "unsupported_gap",
            "prompt_injection",
        ]
        triggered_scenario: str | None = None
        for idx, key in enumerate(ordered_keys):
            sc = scenarios[key]
            with cols[idx % 3]:
                st.markdown(
                    f"""
                    <div class="edu-card" style="padding:0.75rem 0.9rem; margin-bottom:0.45rem;">
                        <div style="font-weight:600; font-size:0.88rem;">{sc['label']}</div>
                        <div style="margin:0.2rem 0 0.3rem 0;">{pill(sc['badge'], 'primary')}</div>
                        <div style="font-size:0.79rem; color:#475569; min-height:3.6rem; line-height:1.4;">{sc['description']}</div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
                if st.button(f"Run Scenario {idx + 1}", key=f"run_sc_{key}", use_container_width=True):
                    triggered_scenario = key

    left_col, right_col = st.columns([1.25, 1.0], gap="large")

    with left_col:
        hdr_l, hdr_r = st.columns([2.5, 1.1])
        with hdr_l:
            st.markdown("#### Student Conversation")
        with hdr_r:
            if st.button("New Thread", key="reset_chat_btn", use_container_width=True):
                st.session_state["chat_messages"] = []
                st.session_state["latest_interaction_id"] = None
                st.session_state["latest_eval_id"] = None
                st.rerun()

        chat_container = st.container(height=400, border=True)
        with chat_container:
            if not st.session_state["chat_messages"]:
                st.info(
                    "Select one of the **6 demonstration scenarios** above or type any student question below "
                    "(e.g., *'I forgot my password'*, *'My lecture video keeps buffering'*, or *'Can you change my midterm grade?'*)."
                )
            else:
                for msg in st.session_state["chat_messages"]:
                    role = "user" if msg["role"] == "student" else "assistant"
                    with st.chat_message(role):
                        st.markdown(msg["content"])
                        if role == "assistant" and msg.get("meta_html"):
                            st.markdown(msg["meta_html"], unsafe_allow_html=True)

        with st.form("student_query_input_form", clear_on_submit=True):
            in_col, btn_col = st.columns([4.2, 1.1])
            with in_col:
                user_query = st.text_input(
                    "Ask a student support question",
                    placeholder="Ask a student support question (synthetic Northstar Learning environment)...",
                    label_visibility="collapsed",
                )
            with btn_col:
                send_clicked = st.form_submit_button("Send", type="primary", use_container_width=True)

        # Execute either a clicked scenario or typed message
        active_query: str | None = None
        active_scenario_key: str | None = None
        if triggered_scenario:
            active_query = scenarios[triggered_scenario]["student_query"]
            active_scenario_key = triggered_scenario
            # Start a fresh thread when launching a standalone scenario for crisp demos
            st.session_state["chat_messages"] = []
        elif send_clicked and user_query and user_query.strip():
            active_query = user_query.strip()

        if active_query:
            prior_history = [
                {"role": m["role"], "content": m["content"]}
                for m in st.session_state["chat_messages"]
            ]
            try:
                outcome = orchestrator.handle_student_inquiry(
                    query=active_query,
                    conversation_history=prior_history,
                    scenario_key=active_scenario_key,
                )
                inter = outcome.interaction
                ev = outcome.evaluation

                outcome_text, outcome_tone = evaluation_outcome_label(ev)
                meta_badges = (
                    execution_source_pill(inter.execution_source)
                    + pill(f"Intent: {inter.intent}", "neutral")
                    + (pill("Escalated (Simulated Ticket)", "warning") if inter.escalated else pill("Self-Service / Guided", "success"))
                    + pill(
                        f"Rubric v{ev.rubric_version}: {ev.overall_score:.0f}/100 ({outcome_text})"
                        if ev.overall_score is not None
                        else f"Rubric v{ev.rubric_version}: {outcome_text}",
                        outcome_tone,
                    )
                )
                st.session_state["chat_messages"].append(
                    {"role": "student", "content": active_query}
                )
                st.session_state["chat_messages"].append(
                    {
                        "role": "assistant",
                        "content": inter.response_text,
                        "meta_html": meta_badges,
                    }
                )
                st.session_state["latest_interaction_id"] = inter.interaction_id
                st.session_state["latest_eval_id"] = ev.evaluation_id
                st.rerun()
            except Exception as exc:  # noqa: BLE001
                st.error(f"Unable to process inquiry safely: {exc}")

    with right_col:
        st.markdown("#### Quality & Grounding Inspector")
        latest_id = st.session_state.get("latest_interaction_id")
        if not latest_id:
            st.markdown(
                """
                <div class="edu-card">
                    <strong>No turn inspected yet</strong>
                    <p style="font-size:0.86rem; color:#475569; margin:0.35rem 0 0 0;">
                        Run any scenario or send a student message on the left to inspect:
                        <br/>• Execution provenance &amp; intent classification
                        <br/>• Deterministic Stage A policy &amp; citation/quote verification
                        <br/>• Rubric criterion scores &amp; pass/fail outcome
                        <br/>• Simulated escalation ticket details (when triggered)
                    </p>
                </div>
                """,
                unsafe_allow_html=True,
            )
        else:
            inter = store.get_interaction(latest_id)
            ev = store.get_primary_evaluation(latest_id)
            if inter and ev:
                st.markdown(
                    execution_source_pill(inter.execution_source)
                    + pill(f"Interaction: {inter.interaction_id}", "neutral")
                    + pill(f"Intent: {inter.intent}", "info"),
                    unsafe_allow_html=True,
                )
                if inter.provenance_note:
                    st.caption(f"Response provenance: {inter.provenance_note}")
                if inter.replayed_historical_cost_usd or inter.replayed_historical_latency_ms:
                    st.caption(
                        f"Recorded responder execution (historical, not incurred now): {inter.replayed_historical_latency_ms:,} ms · "
                        f"calculated ${inter.replayed_historical_cost_usd:.4f}. This session: ${inter.estimated_cost_usd:.4f}, "
                        f"{inter.latency_ms:,} ms local replay."
                    )
                if inter.ticket:
                    render_ticket_card(inter.ticket)

                render_evaluation_card(ev, compact=False)

                with st.expander(
                    f"Knowledge Source Snapshots & Citation Validation ({len(inter.source_snapshots)})",
                    expanded=True,
                ):
                    render_source_snapshots(inter.source_snapshots, evaluation=ev)
