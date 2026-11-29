"""Headless Streamlit AppTest verification across all five principal views and interactive scenario flow."""

from __future__ import annotations

from streamlit.testing.v1 import AppTest

from eduassist.config import PROJECT_ROOT


def test_all_five_streamlit_views_render_without_exception() -> None:
    app_path = str(PROJECT_ROOT / "app.py")
    at = AppTest.from_file(app_path, default_timeout=25)
    at.run()
    assert not at.exception

    # Navigate cleanly through all 5 views via native st.navigation paths / buttons
    for btn_key in (
        "nav_from_ov_support",
        "nav_from_ov_studio",
        "nav_from_ov_review",
        "nav_from_ov_intel",
    ):
        at_nav = AppTest.from_file(app_path, default_timeout=25)
        at_nav.run()
        assert not at_nav.exception
        target_btn = next(b for b in at_nav.button if b.key == btn_key)
        target_btn.click().run()
        assert not at_nav.exception, f"Navigation button '{btn_key}' raised: {at_nav.exception}"

        if btn_key == "nav_from_ov_support":
            run_jordan_btn = next(b for b in at_nav.button if b.key == "run_sc_jordan_exam_quiz")
            run_jordan_btn.click().run()
            assert not at_nav.exception
            assert at_nav.session_state["latest_interaction_id"] is not None
            assert len(at_nav.session_state["chat_messages"]) == 2
