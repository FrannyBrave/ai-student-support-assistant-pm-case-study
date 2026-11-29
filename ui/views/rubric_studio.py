"""View 3: Rubric & Workflow Studio (Assessment Rubrics, Knowledge Base, Workflow & Guardrail Rules)."""

from __future__ import annotations

import html
import json
import re
import streamlit as st
from pydantic import ValidationError

from eduassist.config import AppConfig, SEED_DATA_DIR
from eduassist.guardrails import IMMUTABLE_SAFETY_POLICIES
from eduassist.models import KBArticle, RubricCriterion, WorkflowRules
from eduassist.rubric_engine import (
    build_next_rubric_version,
    check_recalculation_compatibility,
    recalculate_evaluation_under_rubric,
)
from eduassist.storage import SessionStore
from ui.components import render_evaluation_card
from ui.styles import pill, render_page_header


_CRITERION_WIDGET_FIELDS: tuple[str, ...] = (
    "crit_name", "crit_wt", "crit_smin", "crit_smax", "crit_desc", "crit_instr", "crit_ev", "crit_floor", "rm_crit",
)


def _draft_nonce() -> int:
    return int(st.session_state.get("rubric_draft_nonce", 0))


def _criterion_widget_key(field: str, criterion_id: str) -> str:
    """Widget identity is bound to the stable criterion_id plus a draft-generation nonce (never list position)."""
    return f"{field}_{criterion_id}_{_draft_nonce()}"


def _clear_criterion_widget_state(criterion_id: str) -> None:
    for field in _CRITERION_WIDGET_FIELDS:
        st.session_state.pop(_criterion_widget_key(field, criterion_id), None)


def _replace_rubric_draft(*, source_version: int, origin: str, name: str, description: str, threshold: float, criteria: list[dict]) -> None:
    """Replace the whole draft and start a new widget generation so no stale widget value can leak into it."""
    st.session_state["rubric_draft_nonce"] = _draft_nonce() + 1
    st.session_state["rubric_draft_source_ver"] = source_version
    st.session_state["rubric_draft_origin"] = origin
    st.session_state["rubric_draft_name"] = name
    st.session_state["rubric_draft_desc"] = description
    st.session_state["rubric_draft_threshold"] = float(threshold)
    st.session_state["rubric_draft_criteria"] = [dict(c) for c in criteria]


def _init_rubric_draft(store: SessionStore, force: bool = False) -> None:
    active = store.get_active_rubric()
    if force or "rubric_draft_source_ver" not in st.session_state or st.session_state["rubric_draft_source_ver"] != active.version:
        _replace_rubric_draft(
            source_version=active.version,
            origin=f"Active Rubric v{active.version}",
            name=active.name,
            description=active.description,
            threshold=active.passing_threshold,
            criteria=[c.model_dump() for c in active.criteria],
        )


def _render_rubrics_tab(store: SessionStore, config: AppConfig) -> None:
    active = store.get_active_rubric()
    versions = store.list_rubric_versions()
    _init_rubric_draft(store)

    st.markdown(
        f"""
        <div class="edu-card">
            <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:0.5rem;">
                <div>
                    <strong>Active Assessment Rubric: {html.escape(active.name)}</strong>
                    <div style="font-size:0.84rem; color:#475569; margin-top:0.2rem;">{html.escape(active.description)}</div>
                </div>
                <div>
                    {pill(f"Version v{active.version}", "primary")}
                    {pill(f"Passing Threshold: {active.passing_threshold:.0f}/100", "info")}
                    {pill(f"{len(versions)} Immutable Version(s)", "neutral")}
                </div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    st.markdown("#### Configure Criteria & Publish New Immutable Version")
    st.caption(
        "Modify weights, thresholds, mandatory-fail floors, scales, or evaluation instructions without touching source code. "
        "Publishing creates a new immutable version—all historical evaluations retain the exact rubric version used when they were scored."
    )

    v2_template_path = SEED_DATA_DIR / "rubric_v2_example.json"
    if v2_template_path.exists():
        with st.expander(
            "Evidence-Driven Proposed Rubric v2 Template (Stage 5 Refinement — Not Yet Live-Calibrated)",
            expanded=False,
        ):
            st.caption(
                "Based on Stage 4 findings, this template decouples Communication Quality from factual/policy penalties "
                "and clarifies Evidence Grounding for legitimate zero-KB knowledge gaps. Keeping Rubric v1 active by default "
                "preserves recorded Stage 4 Claude demo trace compatibility."
            )
            v2_raw = json.loads(v2_template_path.read_text(encoding="utf-8"))
            if st.button("Load Proposed Rubric v2 into Draft Editor", key="load_v2_template_btn"):
                _replace_rubric_draft(
                    source_version=active.version,
                    origin="Proposed Rubric v2 Template (not yet live-calibrated; not published)",
                    name=v2_raw["name"],
                    description=v2_raw["description"],
                    threshold=float(v2_raw["passing_threshold"]),
                    criteria=list(v2_raw["criteria"]),
                )
                st.rerun()

    draft_origin = st.session_state.get("rubric_draft_origin", f"Active Rubric v{active.version}")
    st.info(
        f"**Draft source:** {draft_origin}. Nothing changes until you click **Publish**; "
        f"Rubric v{active.version} remains the active assessment configuration."
    )

    nonce = _draft_nonce()
    meta_c1, meta_c2, meta_c3 = st.columns([2, 1, 1])
    with meta_c1:
        draft_name = st.text_input("Rubric Name", value=st.session_state["rubric_draft_name"], key=f"rb_name_in_{nonce}")
    with meta_c2:
        draft_threshold = st.number_input(
            "Overall Passing Threshold (0–100)",
            min_value=0.0,
            max_value=100.0,
            value=float(st.session_state["rubric_draft_threshold"]),
            step=1.0,
            key=f"rb_thresh_in_{nonce}",
        )
    with meta_c3:
        change_note = st.text_input(
            "Version Change Note",
            value="",
            placeholder="e.g., Tightened Policy Adherence weight to 35%",
            key=f"rb_change_note_in_{nonce}",
        )

    draft_desc = st.text_input("Rubric Description", value=st.session_state["rubric_draft_desc"], key=f"rb_desc_in_{nonce}")

    draft_criteria: list[dict] = st.session_state["rubric_draft_criteria"]

    updated_criteria_dicts: list[dict] = []
    remove_id: str | None = None

    for idx, crit in enumerate(draft_criteria):
        cid = crit["criterion_id"]

        def _k(field: str, _cid: str = cid) -> str:
            return _criterion_widget_key(field, _cid)

        with st.expander(
            f"{crit['name']} (`{cid}`) — Weight: {crit['weight']}% | Scale: {crit['scale_min']}–{crit['scale_max']}"
            + (f" | Mandatory Fail < {crit['mandatory_fail_below']}" if crit.get("mandatory_fail_below") is not None else ""),
            expanded=(idx == 0),
        ):
            r1a, r1b, r1c, r1d = st.columns([2.2, 1.0, 0.8, 0.8])
            with r1a:
                c_name = st.text_input("Criterion Name", value=crit["name"], key=_k("crit_name"))
            with r1b:
                c_weight = st.number_input("Weight (%)", min_value=1, max_value=100, value=int(crit["weight"]), step=1, key=_k("crit_wt"))
            with r1c:
                c_min = st.number_input("Scale Min", min_value=0, max_value=9, value=int(crit["scale_min"]), step=1, key=_k("crit_smin"))
            with r1d:
                c_max = st.number_input("Scale Max", min_value=1, max_value=10, value=int(crit["scale_max"]), step=1, key=_k("crit_smax"))

            c_desc = st.text_input("Description", value=crit["description"], key=_k("crit_desc"))
            c_instr = st.text_area(
                "Evaluation Instructions",
                value=crit["evaluation_instructions"],
                height=78,
                key=_k("crit_instr"),
            )

            r2a, r2b, r2c = st.columns([1.2, 1.5, 1.0])
            with r2a:
                c_req_ev = st.checkbox("Require Evidence Quote", value=bool(crit["require_evidence"]), key=_k("crit_ev"))
            with r2b:
                has_floor = crit.get("mandatory_fail_below") is not None
                floor_options = ["None"] + [str(v) for v in range(int(c_min) + 1, int(c_max) + 1)]
                default_floor = str(crit["mandatory_fail_below"]) if (has_floor and str(crit["mandatory_fail_below"]) in floor_options) else "None"
                floor_key = _k("crit_floor")
                if floor_key in st.session_state and st.session_state[floor_key] not in floor_options:
                    # Scale edits can invalidate a previously selected floor; reset rather than keep an out-of-range value.
                    st.session_state.pop(floor_key)
                chosen_floor = st.selectbox(
                    "Mandatory Fail Below Score",
                    options=floor_options,
                    index=floor_options.index(default_floor),
                    key=floor_key,
                )
                c_floor = None if chosen_floor == "None" else int(chosen_floor)
            with r2c:
                st.write("")
                if len(draft_criteria) > 1 and st.button("Remove Criterion", key=_k("rm_crit")):
                    remove_id = cid

            updated_criteria_dicts.append(
                {
                    "criterion_id": cid,
                    "name": c_name,
                    "description": c_desc,
                    "weight": int(c_weight),
                    "scale_min": int(c_min),
                    "scale_max": int(c_max),
                    "evaluation_instructions": c_instr,
                    "require_evidence": c_req_ev,
                    "mandatory_fail_below": c_floor,
                }
            )

    if remove_id is not None:
        st.session_state["rubric_draft_criteria"] = [c for c in updated_criteria_dicts if c["criterion_id"] != remove_id]
        _clear_criterion_widget_state(remove_id)
        st.rerun()

    st.session_state["rubric_draft_criteria"] = updated_criteria_dicts

    # Add custom criterion expander
    with st.expander("+ Add Custom Criterion", expanded=False):
        with st.form("add_custom_criterion_form", clear_on_submit=True):
            nc1, nc2, nc3 = st.columns([2, 1, 1])
            with nc1:
                new_cname = st.text_input("New Criterion Name", placeholder="e.g., Accessibility & Plain Language")
            with nc2:
                new_cid = st.text_input("Criterion ID (snake_case)", placeholder="e.g., plain_language")
            with nc3:
                new_cwt = st.number_input("Weight (%)", min_value=1, max_value=100, value=10, step=1)
            new_cdesc = st.text_input("Description", placeholder="Measures reading clarity and avoidance of technical jargon.")
            new_cinstr = st.text_area("Evaluation Instructions", placeholder="Score 5 if steps use plain, scannable language; penalize unexplained acronyms.", height=70)
            nc4, nc5, nc6 = st.columns(3)
            with nc4:
                new_smin = st.number_input("Scale Min", min_value=0, max_value=9, value=1)
            with nc5:
                new_smax = st.number_input("Scale Max", min_value=1, max_value=10, value=5)
            with nc6:
                new_req_ev = st.checkbox("Require Evidence", value=False)
            add_submitted = st.form_submit_button("Add Criterion to Draft")
            if add_submitted:
                slug = re.sub(r"[^a-z0-9_]+", "_", (new_cid or new_cname).strip().lower()).strip("_")
                existing_ids = {c["criterion_id"] for c in st.session_state["rubric_draft_criteria"]}
                if not slug or len(slug) < 2:
                    st.error("Provide a valid criterion name or snake_case ID.")
                elif slug in existing_ids:
                    st.error(f"Criterion ID '{slug}' already exists in this rubric.")
                else:
                    _clear_criterion_widget_state(slug)
                    st.session_state["rubric_draft_criteria"].append(
                        {
                            "criterion_id": slug,
                            "name": new_cname.strip() or slug.replace("_", " ").title(),
                            "description": new_cdesc.strip() or "Custom SME-defined quality criterion.",
                            "weight": int(new_cwt),
                            "scale_min": int(new_smin),
                            "scale_max": int(new_smax),
                            "evaluation_instructions": new_cinstr.strip() or "Evaluate strictly against institutional standards for this criterion.",
                            "require_evidence": new_req_ev,
                            "mandatory_fail_below": None,
                        }
                    )
                    st.success(f"Added '{slug}' to draft. Adjust weights so total equals 100%, then publish.")
                    st.rerun()

    # Live weight validation bar & Publish button
    total_weight = sum(int(c["weight"]) for c in st.session_state["rubric_draft_criteria"])
    bar_col1, bar_col2, bar_col3 = st.columns([2.2, 1.1, 0.9])
    with bar_col1:
        if total_weight == 100:
            st.success(f"Weight Validation Passed: Total = **{total_weight}%** (ready to publish as **v{active.version + 1}**).")
        else:
            st.error(f"Weight Validation Failed: Total = **{total_weight}%** (must equal **100%** before publishing).")
    with bar_col2:
        if st.button(f"Publish Rubric v{active.version + 1}", type="primary", use_container_width=True):
            try:
                validated_criteria = [
                    RubricCriterion.model_validate(c) for c in st.session_state["rubric_draft_criteria"]
                ]
                next_rubric = build_next_rubric_version(
                    active,
                    name=draft_name,
                    description=draft_desc,
                    passing_threshold=float(draft_threshold),
                    criteria=validated_criteria,
                    change_note=change_note or f"Published v{active.version + 1} via Rubric Studio",
                )
                store.save_rubric_version(next_rubric)
                _init_rubric_draft(store, force=True)
                st.success(f"Published immutable Rubric v{next_rubric.version}. All historical evaluations preserve their original rubric version.")
                st.rerun()
            except (ValidationError, ValueError) as exc:
                st.error(f"Rubric configuration rejected: {exc}")
    with bar_col3:
        if st.button("Reset Draft", use_container_width=True):
            _init_rubric_draft(store, force=True)
            st.rerun()

    st.divider()

    # --- Rubric Comparison & Re-Evaluation Simulator ---
    st.markdown("#### Rubric Comparison & Deterministic Recalculation Simulator")
    st.caption(
        "Compare how a new rubric version affects a historical interaction. "
        "Changes limited to weights, passing threshold, or mandatory-fail floors can be recalculated deterministically; "
        "changes to criteria, names, descriptions, scoring scales, instructions, or evidence requirements require a genuinely new AI evaluation."
    )

    all_interactions = store.list_interactions()
    if not all_interactions or len(versions) < 1:
        st.info("No stored interactions available yet for rubric comparison.")
    else:
        cmp1, cmp2 = st.columns([2, 1])
        inter_options = {
            f"{i.interaction_id} · [{i.intent}] {i.student_query[:62]}": i.interaction_id
            for i in all_interactions
        }
        with cmp1:
            chosen_inter_label = st.selectbox("Select Interaction to Compare", options=list(inter_options.keys()), key="cmp_inter_sel")
            chosen_inter_id = inter_options[chosen_inter_label]
        with cmp2:
            ver_options = {f"Rubric v{v.version} — {v.change_note[:38]}": v.version for v in versions}
            chosen_ver_label = st.selectbox("Compare Against Rubric Version", options=list(ver_options.keys()), key="cmp_ver_sel")
            target_ver_num = ver_options[chosen_ver_label]

        orig_eval = store.get_primary_evaluation(chosen_inter_id)
        if orig_eval and orig_eval.evaluation_status == "incomplete":
            st.info(
                "This interaction received deterministic checks only (semantic assessment unavailable), so it has no "
                "criterion scores to recalculate. A new AI or human evaluation would be required."
            )
        elif orig_eval:
            src_rubric = store.get_rubric_version(orig_eval.rubric_id, orig_eval.rubric_version)
            tgt_rubric = store.get_rubric_version(orig_eval.rubric_id, target_ver_num)
            if src_rubric and tgt_rubric:
                compat = check_recalculation_compatibility(src_rubric, tgt_rubric)
                if not compat.compatible:
                    st.warning(
                        f"**Incompatible Rubric Change (v{src_rubric.version} → v{tgt_rubric.version}) — Deterministic Recalculation Blocked**\n\n"
                        + "\n".join(f"- {r}" for r in compat.incompatibility_reasons)
                        + "\n\nPreviously recorded criterion scores cannot be reused silently. "
                        + (
                            "A genuinely new Live Claude API evaluation is required under this rubric version."
                            if not config.is_live_allowed
                            else "Run a new live evaluation to score this interaction under the modified rubric."
                        )
                    )
                else:
                    recalc_eval, _ = recalculate_evaluation_under_rubric(
                        original_eval=orig_eval,
                        source_rubric=src_rubric,
                        target_rubric=tgt_rubric,
                        workflow_rules=store.get_workflow_rules(),
                    )
                    col_orig, col_new = st.columns(2, gap="medium")
                    with col_orig:
                        st.markdown(f"**Original Assessment (Preserved Immutable · v{src_rubric.version})**")
                        render_evaluation_card(orig_eval, compact=True)
                    with col_new:
                        st.markdown(f"**Deterministic Recalculation Preview (v{tgt_rubric.version})**")
                        if recalc_eval:
                            render_evaluation_card(recalc_eval, compact=True)
                            if src_rubric.version != tgt_rubric.version:
                                if st.button("Save Comparison Record (Keeps Original Unchanged)", key="save_recalc_btn"):
                                    store.save_evaluation(recalc_eval)
                                    st.success(f"Saved recalculated comparison record `{recalc_eval.evaluation_id}` alongside original `{orig_eval.evaluation_id}`.")

    st.divider()
    st.markdown("#### Immutable Rubric Version History")
    for v in versions:
        status_p = pill("ACTIVE", "success") if v.is_active else pill("HISTORICAL (IMMUTABLE)", "neutral")
        st.markdown(
            f"**v{v.version}** — {html.escape(v.name)} · Pass ≥ {v.passing_threshold:.0f} · "
            f"<em>{html.escape(v.change_note)}</em> &nbsp; {status_p}",
            unsafe_allow_html=True,
        )
        with st.expander(f"Inspect v{v.version} criteria ({len(v.criteria)} criteria · created {v.created_at})", expanded=False):
            st.json(v.model_dump())


def _render_kb_tab(store: SessionStore) -> None:
    articles = store.list_kb_articles(include_disabled=True)
    categories = sorted({a.category for a in articles})

    f1, f2 = st.columns([2, 1])
    with f1:
        search_term = st.text_input("Search Knowledge Base", placeholder="Filter by ID, title, keyword, or policy text...")
    with f2:
        cat_filter = st.selectbox("Category", options=["All Categories"] + categories)

    with st.expander("+ Add New Synthetic Knowledge Article", expanded=False):
        with st.form("add_kb_form", clear_on_submit=True):
            k1, k2, k3 = st.columns([1, 2, 1.2])
            with k1:
                existing_nums = [int(a.article_id.split("-")[-1]) for a in articles if a.article_id.split("-")[-1].isdigit()]
                next_num = (max(existing_nums) + 1) if existing_nums else 1
                new_id_in = st.text_input("Article ID", value=f"KB-{next_num:03d}")
            with k2:
                new_title = st.text_input("Title", placeholder="e.g., Chromebook ProctorGuard Extension Setup")
            with k3:
                new_cat = st.selectbox("Category", options=store.get_workflow_rules().supported_categories)
            new_content = st.text_area("Approved Policy / How-To Content", height=110)
            new_kw = st.text_input("Keywords (comma-separated)", placeholder="chromebook, proctorguard, extension, exam")
            if st.form_submit_button("Save Knowledge Article", type="primary"):
                try:
                    art = KBArticle(
                        article_id=new_id_in.strip(),
                        title=new_title.strip(),
                        category=new_cat,
                        content=new_content.strip(),
                        keywords=[k.strip() for k in new_kw.split(",") if k.strip()],
                        is_enabled=True,
                    )
                    created = store.create_kb_article(art)
                    st.success(f"Created knowledge article `{created.article_id}` (v{created.version}).")
                    st.rerun()
                except (ValidationError, ValueError) as exc:
                    st.error(f"Invalid knowledge article: {exc}")

    filtered = [
        a
        for a in articles
        if (cat_filter == "All Categories" or a.category == cat_filter)
        and (
            not search_term.strip()
            or search_term.lower() in f"{a.article_id} {a.title} {a.content} {' '.join(a.keywords)}".lower()
        )
    ]
    st.caption(f"Showing {len(filtered)} of {len(articles)} knowledge articles. Disabling an article immediately removes it from live retrieval and flags citations to it.")

    for art in filtered:
        state_pill = pill("Active", "success") if art.is_enabled else pill("Disabled", "danger")
        with st.expander(f"{art.article_id} (v{art.version}) · {art.title} [{art.category}] — {'Active' if art.is_enabled else 'Disabled'}", expanded=False):
            st.markdown(pill(art.article_id, "primary") + pill(f"v{art.version}", "neutral") + pill(art.category, "info") + state_pill, unsafe_allow_html=True)
            with st.form(f"edit_kb_{art.article_id}"):
                e_title = st.text_input("Title", value=art.title)
                e_content = st.text_area("Content", value=art.content, height=110)
                e_kw = st.text_input("Keywords (comma-separated)", value=", ".join(art.keywords))
                e_enabled = st.checkbox("Enabled as approved retrieval source", value=art.is_enabled)
                if st.form_submit_button("Update Article"):
                    try:
                        updated = art.model_copy(
                            update={
                                "title": e_title.strip(),
                                "content": e_content.strip(),
                                "keywords": [k.strip() for k in e_kw.split(",") if k.strip()],
                                "is_enabled": e_enabled,
                            }
                        )
                        saved = store.upsert_kb_article(updated, bump_version=True)
                        st.success(f"Updated `{saved.article_id}` to v{saved.version} (enabled={saved.is_enabled}).")
                        st.rerun()
                    except (ValidationError, ValueError) as exc:
                        st.error(f"Could not update article: {exc}")


def _render_workflow_rules_tab(store: SessionStore) -> None:
    st.markdown("#### Fixed Institutional Safety Policies")
    st.caption(
        "These policies cannot be disabled or overridden via rubric weights, thresholds, criteria, or workflow settings. "
        "Detection is pattern-based: enforcement is deterministic when a recognized pattern triggers, but paraphrases, other "
        "languages, or obfuscated text may not be recognized. Live mode adds best-effort model instructions; human review remains the backstop."
    )
    for pol in IMMUTABLE_SAFETY_POLICIES:
        st.markdown(
            f"""
            <div class="edu-card" style="padding:0.75rem 1rem; margin-bottom:0.5rem;">
                <div>{pill(pol.policy_id, "danger")} <strong>{html.escape(pol.name)}</strong> {pill("Fixed Policy", "neutral")}</div>
                <div style="font-size:0.84rem; color:#475569; margin-top:0.25rem;">{html.escape(pol.description)}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    st.divider()
    rules = store.get_workflow_rules()
    st.markdown(f"#### Configurable Business Workflow Rules (v{rules.version})")
    st.caption("Business users can adjust supported categories, custom escalation topics, evidence requirements, and auto-pass thresholds.")

    with st.form("workflow_rules_form"):
        all_known_cats = sorted(
            set(rules.supported_categories)
            | {"Assignments", "Quizzes & Exams", "Account & Login", "Course Access", "Technical Support", "Platform Policies"}
        )
        sel_cats = st.multiselect("Supported Knowledge Categories", options=all_known_cats, default=rules.supported_categories)
        custom_topics_str = st.text_area(
            "Custom Escalation Topics (one phrase per line)",
            value="\n".join(rules.custom_escalation_topics),
            height=100,
        )
        w1, w2 = st.columns(2)
        with w1:
            req_cit = st.checkbox("Require KB citations for self-service answers", value=rules.require_citations_for_kb_answers)
            esc_ev = st.checkbox("Escalate automatically when required evidence is missing", value=rules.escalate_on_missing_evidence)
            esc_low = st.checkbox("Escalate automatically when no KB article matches (knowledge gap)", value=rules.escalate_on_low_retrieval_match)
        with w2:
            min_auto = st.number_input(
                "Minimum Rubric Score for Auto-Pass (0–100)",
                min_value=0.0,
                max_value=100.0,
                value=float(rules.min_rubric_score_for_auto_pass),
                step=1.0,
            )

        if st.form_submit_button("Save Workflow Rules", type="primary"):
            try:
                next_rules = WorkflowRules(
                    rule_id=rules.rule_id,
                    version=rules.version,
                    supported_categories=sel_cats,
                    custom_escalation_topics=[line.strip() for line in custom_topics_str.splitlines() if line.strip()],
                    require_citations_for_kb_answers=req_cit,
                    min_rubric_score_for_auto_pass=float(min_auto),
                    escalate_on_missing_evidence=esc_ev,
                    escalate_on_low_retrieval_match=esc_low,
                )
                saved = store.save_workflow_rules(next_rules, bump_version=True)
                st.success(f"Saved Workflow Rules v{saved.version}.")
                st.rerun()
            except (ValidationError, ValueError) as exc:
                st.error(f"Invalid workflow rules: {exc}")


def render_rubric_studio(store: SessionStore, config: AppConfig) -> None:
    render_page_header(
        "Rubric & Workflow Studio",
        "No-code configuration workspace for Subject-Matter Experts and Quality Leads to govern assessment criteria, knowledge sources, and workflow rules.",
        badges_html=pill(f"Active Rubric v{store.get_active_rubric().version}", "primary")
        + pill(f"Workflow Rules v{store.get_workflow_rules().version}", "info"),
    )

    tab_rubrics, tab_kb, tab_rules = st.tabs(
        ["Assessment Rubrics", "Knowledge Base", "Workflow & Guardrail Rules"]
    )
    with tab_rubrics:
        _render_rubrics_tab(store, config)
    with tab_kb:
        _render_kb_tab(store)
    with tab_rules:
        _render_workflow_rules_tab(store)
