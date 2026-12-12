"""EduAssist AI — Learning Support & Quality Intelligence Platform (Streamlit Entry Point).

Uses Streamlit's native `st.navigation` + `st.Page` router so every view transition
cleanly unmounts the previous page tree with zero cross-view DOM leakage.
"""

from __future__ import annotations

from uuid import uuid4

import streamlit as st

from eduassist.ai_adapters import SessionUsageTracker
from eduassist.config import load_config
from eduassist.orchestrator import EduAssistOrchestrator
from eduassist.storage import SessionStore
from ui.styles import inject_design_system
from ui.views.intelligence import render_intelligence_view
from ui.views.overview import render_overview
from ui.views.review_queue import render_review_queue
from ui.views.rubric_studio import render_rubric_studio
from ui.views.support_assistant import render_support_assistant

VIEWS: tuple[str, ...] = (
    "Overview & Guided Demo",
    "Student Support Assistant",
    "Rubric & Workflow Studio",
    "Human Review Queue",
    "Quality & Product Intelligence",
)


def _bootstrap_session() -> tuple[SessionStore, EduAssistOrchestrator]:
    if "session_id" not in st.session_state:
        st.session_state["session_id"] = f"web_{uuid4().hex[:12]}"
    if "usage_tracker" not in st.session_state:
        st.session_state["usage_tracker"] = SessionUsageTracker()

    config = load_config()
    store = SessionStore.create_isolated_session(st.session_state["session_id"])
    orchestrator = EduAssistOrchestrator(
        store=store,
        config=config,
        usage_tracker=st.session_state["usage_tracker"],
    )
    return store, orchestrator


def main() -> None:
    st.set_page_config(
        page_title="EduAssist AI — Learning Support & Quality Intelligence",
        page_icon="🎓",
        layout="wide",
        initial_sidebar_state="expanded",
    )
    inject_design_system()

    config = load_config()
    store, orchestrator = _bootstrap_session()

    page_map: dict[str, st.Page] = {}

    def navigate_to(view_name: str) -> None:
        if view_name in page_map:
            st.switch_page(page_map[view_name])

    def _page_overview() -> None:
        render_overview(store, config, navigate_to)

    def _page_support() -> None:
        render_support_assistant(store, config, orchestrator)

    def _page_studio() -> None:
        render_rubric_studio(store, config)

    def _page_review() -> None:
        render_review_queue(store)

    def _page_intelligence() -> None:
        render_intelligence_view(store)

    pages = [
        st.Page(_page_overview, title=VIEWS[0], url_path="overview", default=True),
        st.Page(_page_support, title=VIEWS[1], url_path="support"),
        st.Page(_page_studio, title=VIEWS[2], url_path="studio"),
        st.Page(_page_review, title=VIEWS[3], url_path="review"),
        st.Page(_page_intelligence, title=VIEWS[4], url_path="intelligence"),
    ]
    page_map = {p.title: p for p in pages}

    current_page = st.navigation(pages, position="hidden")

    with st.sidebar:
        st.markdown(
            """
            <div style="padding:0.2rem 0 0.75rem 0;">
                <div style="font-size:1.25rem; font-weight:700; color:#FFFFFF; letter-spacing:-0.02em;">EduAssist AI</div>
                <div style="font-size:0.78rem; color:#94A3B8; margin-top:0.15rem;">Learning Support &amp; Quality Intelligence</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        for p in pages:
            st.page_link(p, label=p.title)

        st.markdown("---")
        mode_color = "#10B981" if config.is_live_allowed else "#60A5FA"
        mode_text = "Live Claude API (Opt-In)" if config.is_live_allowed else "Public Demo (No Paid API)"
        retrieval_label = {
            "hybrid": "Hybrid RAG (Qdrant + BM25 RRF)",
            "vector": "Vector RAG (Qdrant)",
            "lexical": "Lexical BM25",
        }.get(config.retrieval_mode, config.retrieval_mode)
        st.markdown(
            f"""
            <div style="font-size:0.78rem; line-height:1.5;">
                <div style="color:#94A3B8; text-transform:uppercase; font-weight:600; font-size:0.7rem;">Execution Mode</div>
                <div style="color:{mode_color}; font-weight:600;">● {mode_text}</div>
                <div style="color:#94A3B8; margin-top:0.55rem; text-transform:uppercase; font-weight:600; font-size:0.7rem;">Retrieval Engine</div>
                <div style="color:#CBD5E1;">{retrieval_label}</div>
                <div style="color:#94A3B8; margin-top:0.55rem; text-transform:uppercase; font-weight:600; font-size:0.7rem;">Session Isolation</div>
                <div style="color:#CBD5E1;">ID: <code>{st.session_state['session_id']}</code></div>
                <div style="color:#94A3B8; margin-top:0.55rem; text-transform:uppercase; font-weight:600; font-size:0.7rem;">Active Rubric</div>
                <div style="color:#CBD5E1;">v{store.get_active_rubric().version} (Pass ≥ {store.get_active_rubric().passing_threshold:.0f})</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        st.write("")
        if st.button("Reset Isolated Session", use_container_width=True):
            st.session_state["session_id"] = f"web_{uuid4().hex[:12]}"
            st.session_state["chat_messages"] = []
            st.session_state["latest_interaction_id"] = None
            st.session_state["latest_eval_id"] = None
            st.session_state.pop("rubric_draft_source_ver", None)
            st.session_state.pop("opp_prefill", None)
            st.rerun()

        st.markdown(
            """
            <div style="font-size:0.72rem; color:#64748B; margin-top:1rem; line-height:1.4;">
                Portfolio application using fictional Northstar Learning policies &amp; synthetic data only.
            </div>
            """,
            unsafe_allow_html=True,
        )

    current_page.run()


if __name__ == "__main__":
    main()
