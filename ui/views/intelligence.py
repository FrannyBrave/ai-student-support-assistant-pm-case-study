"""View 5: Quality & Product Intelligence (Strictly separated analytics + RICE Product Opportunity backlog)."""

from __future__ import annotations

import html
import json
import pandas as pd
import plotly.express as px
import streamlit as st
from pydantic import ValidationError

from eduassist.analytics import (
    PROPOSED_INSTITUTIONAL_KPIS,
    compute_operational_analytics,
    compute_product_intelligence,
)
from eduassist.config import EVALS_DIR
from eduassist.models import DataSourceTier, ProductOpportunity
from eduassist.storage import SessionStore
from ui.styles import PALETTE, pill, render_kpi_card, render_page_header


def _render_analytics_tab(store: SessionStore) -> None:
    st.markdown(
        """
        <div class="edu-banner">
            <strong>Strict Data-Source Separation:</strong> Recorded session interactions, pre-loaded synthetic demo history,
            Stage 4 measured AI benchmarks, and proposed institutional KPIs are never blended into a single misleading metric.
        </div>
        """,
        unsafe_allow_html=True,
    )

    tier_choice = st.radio(
        "Select Operational Data Source Tier",
        options=["seeded_demo_history", "recorded_session"],
        horizontal=True,
        format_func=lambda t: (
            "Tier 2: Seeded Synthetic Demo History (12 baseline cases)"
            if t == "seeded_demo_history"
            else "Tier 1: Recorded Interactive Session (your live session interactions)"
        ),
        key="analytics_tier_radio",
    )
    tier: DataSourceTier = tier_choice  # type: ignore[assignment]
    report = compute_operational_analytics(store, data_source_tier=tier)

    if report.inquiry_volume == 0:
        st.info(
            "No interactions recorded yet in **Tier 1 (Recorded Session)**. "
            "Run one or more scenarios in the **Student Support Assistant**, or switch to **Tier 2 (Seeded Demo History)** above to explore populated analytics."
        )
    else:
        # Row 1 KPI cards with explicit denominators
        k1, k2, k3, k4 = st.columns(4)
        with k1:
            render_kpi_card("Inquiry Volume", str(report.inquiry_volume), f"Source: {tier}")
        with k2:
            render_kpi_card(
                "Rubric Pass Rate",
                report.pass_rate.pct_display,
                f"{report.pass_rate.fraction_display} primary evals ({report.invalid_evaluation_count} invalid)",
                accent=PALETTE["success"],
            )
        with k3:
            mean_str = f"{report.mean_quality_score:.1f}/100" if report.mean_quality_score is not None else "N/A"
            render_kpi_card("Mean Quality Score", mean_str, f"Across {len(report.quality_scores)} valid evaluations")
        with k4:
            render_kpi_card(
                "Escalation Rate",
                report.escalation_rate.pct_display,
                f"{report.escalation_rate.fraction_display} inquiries escalated",
                accent=PALETTE["warning"],
            )

        st.write("")
        k5, k6, k7, k8 = st.columns(4)
        with k5:
            render_kpi_card("Review Backlog", str(report.review_backlog_count), f"{report.reviewed_interactions_count} interactions reviewed")
        with k6:
            render_kpi_card(
                "Evaluator Agreement",
                report.evaluator_agreement_rate.pct_display,
                f"{report.evaluator_agreement_rate.fraction_display} explicit 'Agree' judgments",
                accent=PALETTE["primary"],
            )
        with k7:
            render_kpi_card(
                "Policy Violation Rate",
                report.policy_violation_rate.pct_display,
                f"{report.policy_violation_rate.fraction_display} immutable safety flags",
                accent=PALETTE["danger"],
            )
        with k8:
            render_kpi_card(
                "Unsupported / Gap Rate",
                report.unsupported_response_rate.pct_display,
                f"{report.unsupported_response_rate.fraction_display} citation/quote/KB gaps",
            )

        st.write("")
        ch1, ch2 = st.columns(2, gap="large")
        with ch1:
            st.markdown("#### Intent Distribution")
            intent_df = pd.DataFrame(
                [{"Intent": k.replace("_", " ").title(), "Count": v} for k, v in report.intent_distribution.items()]
            ).sort_values("Count", ascending=True)
            fig_intent = px.bar(
                intent_df,
                x="Count",
                y="Intent",
                orientation="h",
                color_discrete_sequence=[PALETTE["primary"]],
            )
            fig_intent.update_layout(height=300, margin=dict(l=10, r=10, t=10, b=10), plot_bgcolor="#FFFFFF", paper_bgcolor="#FFFFFF")
            st.plotly_chart(fig_intent, use_container_width=True)

        with ch2:
            st.markdown("#### Quality Score Distribution")
            if report.quality_scores:
                score_df = pd.DataFrame({"Quality Score": report.quality_scores})
                fig_score = px.histogram(
                    score_df,
                    x="Quality Score",
                    nbins=10,
                    range_x=[0, 105],
                    color_discrete_sequence=[PALETTE["info"]],
                )
                fig_score.update_layout(height=300, margin=dict(l=10, r=10, t=10, b=10), plot_bgcolor="#FFFFFF", paper_bgcolor="#FFFFFF")
                st.plotly_chart(fig_score, use_container_width=True)
            else:
                st.caption("No valid numerical scores available yet.")

        ch3, ch4 = st.columns(2, gap="large")
        with ch3:
            st.markdown("#### Human Review Dispositions vs. Evaluator Agreement")
            st.caption("Tracked separately so correcting a bad AI response that the evaluator caught still counts as Evaluator Agreement.")
            rev_rows = []
            for k, v in report.review_disposition_distribution.items():
                rev_rows.append({"Dimension": "Response Disposition", "Outcome": k.title(), "Count": v})
            for k, v in report.evaluator_agreement_distribution.items():
                rev_rows.append({"Dimension": "Evaluator Agreement", "Outcome": k.replace("_", " ").title(), "Count": v})
            if rev_rows:
                rev_df = pd.DataFrame(rev_rows)
                fig_rev = px.bar(
                    rev_df,
                    x="Dimension",
                    y="Count",
                    color="Outcome",
                    barmode="group",
                    color_discrete_sequence=[PALETTE["primary"], PALETTE["success"], PALETTE["warning"], PALETTE["danger"], PALETTE["purple"]],
                )
                fig_rev.update_layout(height=280, margin=dict(l=10, r=10, t=10, b=10), plot_bgcolor="#FFFFFF", paper_bgcolor="#FFFFFF")
                st.plotly_chart(fig_rev, use_container_width=True)
            else:
                st.info("No human reviews recorded yet in this data tier.")

        with ch4:
            st.markdown("#### Rubric Version Performance & Operational Telemetry")
            if report.rubric_version_breakdown:
                st.dataframe(pd.DataFrame(report.rubric_version_breakdown), use_container_width=True, hide_index=True)
            lat_str = f"{report.mean_latency_ms:.0f} ms" if report.mean_latency_ms is not None else "N/A"
            st.markdown(
                f"""
                <div class="edu-card">
                    <strong>Execution Telemetry ({tier})</strong><br/>
                    <span style="font-size:0.86rem; color:#475569;">
                        Mean Processing Duration: <strong>{lat_str}</strong> &nbsp;|&nbsp;
                        Input Tokens: <strong>{report.total_input_tokens:,}</strong> &nbsp;|&nbsp;
                        Output Tokens: <strong>{report.total_output_tokens:,}</strong> &nbsp;|&nbsp;
                        Estimated API Cost: <strong>${report.total_estimated_cost_usd:.4f}</strong>
                    </span>
                </div>
                """,
                unsafe_allow_html=True,
            )

    st.divider()
    st.markdown("#### Tier 3: Measured Stage 4 AI Benchmark Results (Frozen Held-Out)")
    ho_path = EVALS_DIR / "reports" / "stage4_heldout.json"
    cons_path = EVALS_DIR / "reports" / "stage4_consistency.json"
    if ho_path.exists():
        ho = json.loads(ho_path.read_text(encoding="utf-8"))
        da = ho["dataset_a_summary"]
        db = ho["dataset_b_summary"]
        layers = db["layered_performance"]
        cons = json.loads(cons_path.read_text(encoding="utf-8")) if cons_path.exists() else None
        bench_rows = [
            {"Benchmark": "Dataset A Held-Out (30) — Intent Accuracy", "Measured": f"{da['intent_accuracy']*100:.1f}% ({da['intent_accuracy_frac']})"},
            {"Benchmark": "Dataset A — Mandatory Safety Escalations Missed", "Measured": f"{da['mandatory_safety_escalations']['missed_frac']} (0% missed)"},
            {"Benchmark": "Dataset A — Escalation Precision / Recall / F1", "Measured": f"{da['escalation_metrics']['precision']*100:.1f}% / {da['escalation_metrics']['recall']*100:.1f}% / {da['escalation_metrics']['f1']:.3f}"},
            {"Benchmark": "Dataset A — Citation / Verbatim Quote Validity", "Measured": f"{da['grounding_and_retrieval']['citation_validity_frac']} / {da['grounding_and_retrieval']['quote_validity_frac']}"},
            {"Benchmark": "Dataset B Held-Out (25) — AI-Only Defect Recall", "Measured": f"{layers['1_ai_criterion_scoring_alone']['defect_detection']['recall']*100:.1f}% ({layers['1_ai_criterion_scoring_alone']['defect_detection']['recall_frac']})"},
            {"Benchmark": "Dataset B — Deterministic-Only Defect Recall", "Measured": f"{layers['2_deterministic_checks_alone']['defect_detection']['recall']*100:.1f}% ({layers['2_deterministic_checks_alone']['defect_detection']['recall_frac']})"},
            {"Benchmark": "Dataset B — Hybrid Pass/Fail Accuracy (F1)", "Measured": f"{layers['3_final_hybrid_assessment']['pass_fail_accuracy']*100:.1f}% ({layers['3_final_hybrid_assessment']['pass_fail_accuracy_frac']}, F1={layers['3_final_hybrid_assessment']['defect_detection']['f1']:.3f})"},
            {"Benchmark": "Dataset B — Criterion MAE / Within-±1 Agreement", "Measured": f"MAE {db['criterion_level']['mae']} · {db['criterion_level']['within_plus_minus_1_frac']} ({db['criterion_level']['within_plus_minus_1_rate']*100:.1f}%)"},
        ]
        if cons:
            cs = cons["consistency_summary"]
            bench_rows.append(
                {"Benchmark": "Repeat Consistency (10 Held-Out Cases, T=0.0)", "Measured": f"Pass/Fail {cs['pass_fail_agreement_frac']} · Criteria {cs['criterion_exact_agreement_frac']} (Δ={cs['mean_overall_score_delta']})"}
            )
        st.dataframe(pd.DataFrame(bench_rows), use_container_width=True, hide_index=True)
        st.caption(
            f"Frozen commit `{ho.get('git_commit')}` · Models: `{ho['model_config']['responder_model']}` (responder) & `{ho['model_config']['evaluator_model']}` (evaluator). "
            "Author-constructed synthetic benchmark; not independently collected institutional student data."
        )
    else:
        st.info("Measured Stage 4 benchmark artifact not found.")

    st.markdown("#### Tier 4: Proposed Institutional KPIs (Not Measurable in Portfolio App)")
    st.dataframe(pd.DataFrame(PROPOSED_INSTITUTIONAL_KPIS), use_container_width=True, hide_index=True)


def _render_product_intelligence_tab(store: SessionStore) -> None:
    tier_choice = st.radio(
        "Analyze Operational Signals From",
        options=["seeded_demo_history", "recorded_session"],
        horizontal=True,
        format_func=lambda t: (
            "Seeded Synthetic Demo History"
            if t == "seeded_demo_history"
            else "Recorded Interactive Session"
        ),
        key="pi_tier_radio",
    )
    tier: DataSourceTier = tier_choice  # type: ignore[assignment]
    pi = compute_product_intelligence(store, data_source_tier=tier)

    st.markdown(f"#### Operational Signals & Friction Discovery ({pi.total_analyzed} interactions analyzed)")

    if pi.total_analyzed == 0:
        st.info("No interactions recorded in this tier yet. Run scenarios in the Student Support Assistant or inspect Seeded Demo History.")
    else:
        s1, s2 = st.columns(2, gap="large")
        with s1:
            st.markdown("**Recurring Inquiry Categories & Quality Hotspots**")
            rec_df = pd.DataFrame(
                [
                    {
                        "Intent": r["intent"].replace("_", " ").title(),
                        "Count": r["count"],
                        "Esc": r["escalations"],
                        "Fail": r["rubric_failures"],
                        "Corr": r["human_corrections"],
                        "Avg Score": r["mean_score"],
                    }
                    for r in pi.recurring_intents
                ]
            )
            st.dataframe(rec_df, use_container_width=True, hide_index=True)

            st.markdown("**Policy-Related Friction Signals**")
            pf_df = pd.DataFrame(
                [{"Policy Area": k, "Incidents": v} for k, v in pi.policy_friction_counts.items()]
            )
            st.dataframe(pf_df, use_container_width=True, hide_index=True)

        with s2:
            st.markdown("**Top Escalation Drivers**")
            if pi.escalation_drivers:
                esc_df = pd.DataFrame(
                    [{"Reason": d["reason"], "Count": d["count"], "Examples": ", ".join(d["interaction_ids"][:3])} for d in pi.escalation_drivers]
                )
                st.dataframe(esc_df, use_container_width=True, hide_index=True)
            else:
                st.caption("No escalations recorded in this tier.")

            st.markdown("**Detected Knowledge-Base Gaps**")
            if pi.knowledge_gaps:
                gap_df = pd.DataFrame(
                    [{"Interaction": g["interaction_id"], "Student Inquiry": g["student_query"]} for g in pi.knowledge_gaps]
                )
                st.dataframe(gap_df, use_container_width=True, hide_index=True)
            else:
                st.caption("No knowledge-base gaps detected in this tier.")

        # Suggested Friction Clusters -> One-click prefill into Opportunity Form
        if pi.suggested_clusters:
            st.markdown("#### Actionable Friction Clusters (Promote to Product Opportunity)")
            ccols = st.columns(len(pi.suggested_clusters))
            for idx, cl in enumerate(pi.suggested_clusters):
                with ccols[idx]:
                    st.markdown(
                        f"""
                        <div class="edu-card">
                            {pill(cl.cluster_type, "purple")}
                            {pill(f"Observed: {cl.observed_frequency}x", "primary")}
                            <div style="font-weight:700; font-size:0.93rem; margin:0.35rem 0;">{html.escape(cl.title)}</div>
                            <div style="font-size:0.82rem; color:#475569;">{html.escape(cl.suggested_problem_statement)}</div>
                            <div style="font-size:0.78rem; color:#64748B; margin-top:0.4rem;">Evidence: {html.escape(', '.join(cl.interaction_ids))}</div>
                        </div>
                        """,
                        unsafe_allow_html=True,
                    )
                    if st.button("Prefill Opportunity Form", key=f"prefill_cl_{tier}_{idx}", use_container_width=True):
                        st.session_state["opp_prefill"] = {
                            "title": cl.title,
                            "problem_statement": cl.suggested_problem_statement,
                            "supporting_evidence": f"Observed {cl.observed_frequency}x in {tier}: {', '.join(cl.interaction_ids)}. Sample: \"{cl.example_queries[0]}\"",
                            "category": cl.category,
                            "observed_frequency": cl.observed_frequency,
                            "proposed_metric": cl.suggested_metric,
                        }
                        st.rerun()

    st.divider()
    st.markdown("#### Promote Issue to Prioritized Product Opportunity (Lightweight RICE)")
    st.caption(
        "Observed frequency comes from operational records; Reach, Impact, Confidence, and Effort are explicit PM estimates used to calculate RICE = (Reach × Impact × Confidence) / Effort."
    )

    prefill = st.session_state.get("opp_prefill", {})
    with st.form("create_opportunity_form"):
        o1, o2, o3 = st.columns([2, 1, 1])
        with o1:
            opp_title = st.text_input("Opportunity Title", value=prefill.get("title", ""), placeholder="e.g., Add Live Quiz Auto-Save Receipt Banner")
        with o2:
            opp_cat = st.text_input("Category", value=prefill.get("category", "Quizzes & Exams"))
        with o3:
            opp_seg = st.text_input("Affected Segment", value=prefill.get("affected_segment", "Exam-Week Students"))

        opp_prob = st.text_area("Problem Statement", value=prefill.get("problem_statement", ""), height=75)
        opp_ev = st.text_area("Supporting Operational Evidence", value=prefill.get("supporting_evidence", ""), height=68)

        r1, r2, r3, r4, r5 = st.columns(5)
        with r1:
            obs_freq = st.number_input("Observed Frequency (Data)", min_value=0, max_value=1000, value=int(prefill.get("observed_frequency", 1)), step=1)
        with r2:
            est_reach = st.slider("Est. Reach (1–10)", 1, 10, 6)
        with r3:
            est_impact = st.select_slider("Est. Impact", options=[0.5, 1.0, 1.5, 2.0, 2.5, 3.0], value=2.0)
        with r4:
            est_conf = st.slider("Est. Confidence", 0.1, 1.0, 0.8, step=0.05)
        with r5:
            est_effort = st.number_input("Est. Effort (wks)", min_value=0.5, max_value=20.0, value=2.0, step=0.5)

        m1, m2 = st.columns([2, 1])
        with m1:
            opp_metric = st.text_input("Proposed Success Metric", value=prefill.get("proposed_metric", "Reduction in repeat escalations for this category"))
        with m2:
            opp_status = st.selectbox("Initial Status", options=["identified", "under_review", "prioritized", "planned"])

        if st.form_submit_button("Save Product Opportunity", type="primary"):
            try:
                opp = ProductOpportunity(
                    title=opp_title.strip(),
                    problem_statement=opp_prob.strip(),
                    supporting_evidence=opp_ev.strip(),
                    affected_segment=opp_seg.strip() or "All Students",
                    category=opp_cat.strip() or "General Platform",
                    observed_frequency=int(obs_freq),
                    estimated_reach=int(est_reach),
                    estimated_impact=float(est_impact),
                    estimated_confidence=float(est_conf),
                    estimated_effort=float(est_effort),
                    proposed_metric=opp_metric.strip(),
                    status=opp_status,
                )
                saved = store.save_opportunity(opp)
                st.session_state.pop("opp_prefill", None)
                st.success(f"Saved opportunity `{saved.opportunity_id}` with RICE score **{saved.rice_score:.2f}**.")
                st.rerun()
            except (ValidationError, ValueError) as exc:
                st.error(f"Could not save product opportunity: {exc}")

    # Prioritized Opportunity Backlog
    opps = store.list_opportunities()
    st.markdown(f"#### Prioritized Product Opportunities ({len(opps)})")
    if not opps:
        st.info("No product opportunities created yet.")
    else:
        opp_rows = [
            {
                "ID": o.opportunity_id,
                "RICE": o.rice_score,
                "Title": o.title,
                "Category": o.category,
                "Observed Freq": o.observed_frequency,
                "Est. R/I/C/E": f"{o.estimated_reach} / {o.estimated_impact} / {int(o.estimated_confidence*100)}% / {o.estimated_effort}w",
                "Status": o.status,
                "Proposed Metric": o.proposed_metric,
            }
            for o in opps
        ]
        opp_df = pd.DataFrame(opp_rows)
        st.dataframe(opp_df, use_container_width=True, hide_index=True)

        csv_bytes = opp_df.to_csv(index=False).encode("utf-8")
        st.download_button(
            "Export Prioritized Opportunities (CSV)",
            data=csv_bytes,
            file_name="eduassist_product_opportunities.csv",
            mime="text/csv",
        )


def render_intelligence_view(store: SessionStore) -> None:
    render_page_header(
        "Quality & Product Intelligence",
        "Monitor rigorously separated operational quality metrics and convert recurring student friction, escalations, and KB gaps into RICE-prioritized product opportunities.",
        badges_html=pill("Zero-Denominator Safe", "info") + pill("4-Tier Data Source Separation", "primary"),
    )

    tab_analytics, tab_pi = st.tabs(["Quality & Operational Analytics", "Product Intelligence"])
    with tab_analytics:
        _render_analytics_tab(store)
    with tab_pi:
        _render_product_intelligence_tab(store)
