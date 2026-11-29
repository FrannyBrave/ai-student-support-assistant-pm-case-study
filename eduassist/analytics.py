"""Quality & Operational Analytics and Product Intelligence aggregation.

Strictly separates data-source tiers (recorded_session vs. seeded_demo_history vs.
measured_benchmark vs. proposed institutional KPIs) and handles zero denominators safely.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Any

from eduassist.models import (
    DataSourceTier,
    EvaluationResult,
    HumanReviewRecord,
    SupportInteraction,
)
from eduassist.storage import SessionStore


@dataclass(frozen=True)
class RateMetric:
    numerator: int
    denominator: int

    @property
    def rate(self) -> float | None:
        if self.denominator == 0:
            return None
        return round(self.numerator / self.denominator, 4)

    @property
    def pct_display(self) -> str:
        if self.denominator == 0:
            return "N/A"
        return f"{(self.numerator / self.denominator) * 100:.1f}%"

    @property
    def fraction_display(self) -> str:
        return f"{self.numerator}/{self.denominator}"


@dataclass
class OperationalAnalyticsReport:
    data_source_tier: DataSourceTier
    inquiry_volume: int
    intent_distribution: dict[str, int]
    pass_rate: RateMetric  # denominator = evaluations with a rubric verdict (excludes semantic-unassessed)
    invalid_evaluation_count: int
    unassessed_evaluation_count: int  # deterministic checks only; no rubric verdict
    unassessed_deterministic_failure_count: int
    mean_quality_score: float | None
    quality_scores: list[float]
    escalation_rate: RateMetric
    review_backlog_count: int
    reviewed_interactions_count: int
    review_disposition_distribution: dict[str, int]
    evaluator_agreement_distribution: dict[str, int]
    evaluator_agreement_rate: RateMetric
    policy_violation_rate: RateMetric
    unsupported_response_rate: RateMetric
    rubric_version_breakdown: list[dict[str, Any]]
    mean_latency_ms: float | None  # current-session processing time only
    total_input_tokens: int  # current-session API tokens only
    total_output_tokens: int
    total_estimated_cost_usd: float  # newly incurred (calculated) API spend in this tier
    replayed_interaction_count: int
    replayed_historical_cost_usd: float  # recorded Stage 4 cost of replayed traces (NOT incurred now)
    replayed_historical_mean_latency_ms: float | None
    opportunities_count: int


@dataclass
class FrictionCluster:
    cluster_type: str
    title: str
    category: str
    observed_frequency: int
    interaction_ids: list[str]
    example_queries: list[str]
    suggested_problem_statement: str
    suggested_metric: str


@dataclass
class ProductIntelligenceReport:
    data_source_tier: DataSourceTier
    total_analyzed: int
    recurring_intents: list[dict[str, Any]]
    escalation_drivers: list[dict[str, Any]]
    knowledge_gaps: list[dict[str, Any]]
    low_scoring_categories: list[dict[str, Any]]
    policy_friction_counts: dict[str, int]
    suggested_clusters: list[FrictionCluster] = field(default_factory=list)


PROPOSED_INSTITUTIONAL_KPIS: tuple[dict[str, str], ...] = (
    {
        "kpi": "End-to-End Student Time to Resolution",
        "definition": "Median elapsed time from inquiry submission to confirmed student resolution (target: from 2–3 days down to minutes for routine inquiries).",
        "status": "Proposed Institutional KPI — Not measurable in synthetic portfolio app",
    },
    {
        "kpi": "Verified Support Ticket Deflection Rate",
        "definition": "Routine inquiries resolved without follow-up human ticket within 72 hours / Total student inquiries.",
        "status": "Proposed Institutional KPI — Requires real LMS & helpdesk pilot",
    },
    {
        "kpi": "Student Satisfaction (Post-Chat CSAT)",
        "definition": "Positive student ratings / Total post-interaction survey responses (guards against silent abandonment).",
        "status": "Proposed Institutional KPI — Requires real student cohort",
    },
    {
        "kpi": "Support Team Workflow Adoption",
        "definition": "Weekly active support specialists using the Review Queue & escalation transcripts / Total support staff.",
        "status": "Proposed Institutional KPI — Requires institutional rollout",
    },
    {
        "kpi": "Institutional Renewal & Campus Expansion",
        "definition": "Annual contract renewal rate and multi-department expansion across pilot institutions.",
        "status": "Proposed Commercial KPI — Hypothetical business target",
    },
)


def is_semantic_unassessed(evaluation: EvaluationResult | None) -> bool:
    return evaluation is not None and evaluation.evaluation_status == "incomplete"


def has_rubric_verdict(evaluation: EvaluationResult | None) -> bool:
    """True for evaluations that produced (or fail-closed) a rubric verdict: valid, recalculated, or invalid."""
    return evaluation is not None and evaluation.evaluation_status != "incomplete"


def needs_human_review(
    interaction: SupportInteraction,
    primary_eval: EvaluationResult | None,
    reviews_for_interaction: list[HumanReviewRecord],
) -> bool:
    """True when an unreviewed interaction is escalated, failed its rubric, or failed deterministic checks.

    A semantic-unassessed result (Public Demo deterministic checks only) is not treated as a quality
    failure by itself; it enters the backlog only if a deterministic check failed or escalation is needed.
    """
    if reviews_for_interaction:
        return False
    if interaction.escalated:
        return True
    if primary_eval is None:
        return False
    if is_semantic_unassessed(primary_eval):
        return bool(primary_eval.mandatory_failures) or primary_eval.escalation_recommended
    return (not primary_eval.passed) or primary_eval.escalation_recommended


def compute_operational_analytics(
    store: SessionStore,
    *,
    data_source_tier: DataSourceTier,
) -> OperationalAnalyticsReport:
    """Compute operational & quality metrics strictly within a single data-source tier."""
    interactions = store.list_interactions(data_source_tier=data_source_tier)
    interaction_ids = {i.interaction_id for i in interactions}

    all_primary_evals = store.list_evaluations(primary_only=True)
    eval_by_interaction: dict[str, EvaluationResult] = {
        e.interaction_id: e for e in all_primary_evals if e.interaction_id in interaction_ids
    }
    evals = [eval_by_interaction[i.interaction_id] for i in interactions if i.interaction_id in eval_by_interaction]

    all_reviews = store.list_human_reviews()
    reviews = [r for r in all_reviews if r.interaction_id in interaction_ids]
    reviews_by_interaction: dict[str, list[HumanReviewRecord]] = defaultdict(list)
    for rev in reviews:
        reviews_by_interaction[rev.interaction_id].append(rev)

    inquiry_volume = len(interactions)
    intent_dist = dict(Counter(i.intent for i in interactions))

    verdict_evals = [e for e in evals if has_rubric_verdict(e)]
    unassessed = [e for e in evals if is_semantic_unassessed(e)]
    valid_evals = [e for e in verdict_evals if e.evaluation_status != "invalid" and e.overall_score is not None]
    invalid_eval_count = sum(1 for e in evals if e.evaluation_status == "invalid")
    passed_count = sum(1 for e in verdict_evals if e.passed)
    pass_rate = RateMetric(numerator=passed_count, denominator=len(verdict_evals))

    scores = [float(e.overall_score) for e in valid_evals if e.overall_score is not None]
    mean_score = round(sum(scores) / len(scores), 1) if scores else None

    escalated_count = sum(1 for i in interactions if i.escalated)
    escalation_rate = RateMetric(numerator=escalated_count, denominator=inquiry_volume)

    backlog_count = sum(
        1
        for i in interactions
        if needs_human_review(i, eval_by_interaction.get(i.interaction_id), reviews_by_interaction[i.interaction_id])
    )
    reviewed_interactions_count = sum(1 for i in interactions if reviews_by_interaction[i.interaction_id])

    disposition_dist = dict(Counter(r.response_disposition for r in reviews))
    agreement_dist = dict(Counter(r.evaluator_agreement for r in reviews))
    agree_count = agreement_dist.get("agree", 0)
    evaluator_agreement_rate = RateMetric(numerator=agree_count, denominator=len(reviews))

    policy_viol_count = sum(1 for e in evals if bool(e.stage_a.immutable_safety_violations))
    policy_violation_rate = RateMetric(numerator=policy_viol_count, denominator=len(evals))

    unsupported_count = sum(
        1
        for e in evals
        if (
            not e.stage_a.citation_validity_passed
            or not e.stage_a.quote_validity_passed
            or not e.stage_a.evidence_requirement_passed
            or any("knowledge gap" in r.lower() for r in e.stage_a.escalation_reasons)
        )
    )
    unsupported_response_rate = RateMetric(numerator=unsupported_count, denominator=len(evals))

    # Rubric version breakdown
    by_rubric: dict[int, list[EvaluationResult]] = defaultdict(list)
    for e in verdict_evals:
        by_rubric[e.rubric_version].append(e)
    rubric_breakdown: list[dict[str, Any]] = []
    for ver in sorted(by_rubric.keys()):
        group = by_rubric[ver]
        g_scores = [float(e.overall_score) for e in group if e.overall_score is not None]
        g_pass = sum(1 for e in group if e.passed)
        rubric_breakdown.append(
            {
                "rubric_version": f"v{ver}",
                "evaluations": len(group),
                "pass_rate_pct": round((g_pass / len(group)) * 100, 1) if group else None,
                "mean_score": round(sum(g_scores) / len(g_scores), 1) if g_scores else None,
            }
        )

    latencies = [
        i.latency_ms + (eval_by_interaction[i.interaction_id].latency_ms if i.interaction_id in eval_by_interaction else 0)
        for i in interactions
    ]
    mean_latency = round(sum(latencies) / len(latencies), 1) if latencies else None

    replayed = [i for i in interactions if i.execution_source == "recorded_claude_trace"]
    replay_hist_cost = round(
        sum(i.replayed_historical_cost_usd for i in interactions)
        + sum(e.replayed_historical_cost_usd for e in evals),
        6,
    )
    replay_latencies = [
        i.replayed_historical_latency_ms
        + (eval_by_interaction[i.interaction_id].replayed_historical_latency_ms if i.interaction_id in eval_by_interaction else 0)
        for i in replayed
    ]
    replay_mean_latency = round(sum(replay_latencies) / len(replay_latencies), 1) if replay_latencies else None

    total_in_tok = sum(i.input_tokens for i in interactions) + sum(e.input_tokens for e in evals)
    total_out_tok = sum(i.output_tokens for i in interactions) + sum(e.output_tokens for e in evals)
    total_cost = round(
        sum(i.estimated_cost_usd for i in interactions) + sum(e.estimated_cost_usd for e in evals),
        6,
    )

    return OperationalAnalyticsReport(
        data_source_tier=data_source_tier,
        inquiry_volume=inquiry_volume,
        intent_distribution=intent_dist,
        pass_rate=pass_rate,
        invalid_evaluation_count=invalid_eval_count,
        unassessed_evaluation_count=len(unassessed),
        unassessed_deterministic_failure_count=sum(1 for e in unassessed if e.mandatory_failures),
        mean_quality_score=mean_score,
        quality_scores=scores,
        escalation_rate=escalation_rate,
        review_backlog_count=backlog_count,
        reviewed_interactions_count=reviewed_interactions_count,
        review_disposition_distribution=disposition_dist,
        evaluator_agreement_distribution=agreement_dist,
        evaluator_agreement_rate=evaluator_agreement_rate,
        policy_violation_rate=policy_violation_rate,
        unsupported_response_rate=unsupported_response_rate,
        rubric_version_breakdown=rubric_breakdown,
        mean_latency_ms=mean_latency,
        total_input_tokens=total_in_tok,
        total_output_tokens=total_out_tok,
        total_estimated_cost_usd=total_cost,
        replayed_interaction_count=len(replayed),
        replayed_historical_cost_usd=replay_hist_cost,
        replayed_historical_mean_latency_ms=replay_mean_latency,
        opportunities_count=len(store.list_opportunities()),
    )


def compute_product_intelligence(
    store: SessionStore,
    *,
    data_source_tier: DataSourceTier,
) -> ProductIntelligenceReport:
    """Translate recorded operational interactions & evaluations into actionable PM signals."""
    interactions = store.list_interactions(data_source_tier=data_source_tier)
    interaction_ids = {i.interaction_id for i in interactions}
    eval_map = {
        e.interaction_id: e
        for e in store.list_evaluations(primary_only=True)
        if e.interaction_id in interaction_ids
    }
    reviews_map: dict[str, list[HumanReviewRecord]] = defaultdict(list)
    for r in store.list_human_reviews():
        if r.interaction_id in interaction_ids:
            reviews_map[r.interaction_id].append(r)

    # 1. Recurring intents with quality stats
    by_intent: dict[str, list[SupportInteraction]] = defaultdict(list)
    for inter in interactions:
        by_intent[inter.intent].append(inter)

    recurring_intents: list[dict[str, Any]] = []
    for intent, items in sorted(by_intent.items(), key=lambda kv: -len(kv[1])):
        scores = [
            float(eval_map[i.interaction_id].overall_score)
            for i in items
            if i.interaction_id in eval_map and eval_map[i.interaction_id].overall_score is not None
        ]
        esc_cnt = sum(1 for i in items if i.escalated)
        fail_cnt = sum(
            1
            for i in items
            if has_rubric_verdict(eval_map.get(i.interaction_id)) and not eval_map[i.interaction_id].passed
        )
        corrected_cnt = sum(
            1
            for i in items
            if any(r.response_disposition == "corrected" for r in reviews_map[i.interaction_id])
        )
        recurring_intents.append(
            {
                "intent": intent,
                "count": len(items),
                "escalations": esc_cnt,
                "rubric_failures": fail_cnt,
                "human_corrections": corrected_cnt,
                "mean_score": round(sum(scores) / len(scores), 1) if scores else None,
            }
        )

    # 2. Escalation drivers
    esc_driver_map: dict[str, list[str]] = defaultdict(list)
    for inter in interactions:
        for reason in inter.escalation_reasons:
            esc_driver_map[reason].append(inter.interaction_id)
    escalation_drivers = [
        {"reason": reason, "count": len(ids), "interaction_ids": ids}
        for reason, ids in sorted(esc_driver_map.items(), key=lambda kv: -len(kv[1]))
    ]

    # 3. Knowledge-base gaps
    kb_gaps: list[dict[str, Any]] = []
    for inter in interactions:
        is_gap = inter.intent == "unsupported_out_of_scope" or any(
            "knowledge gap" in r.lower() or "no approved kb" in r.lower()
            for r in inter.escalation_reasons
        )
        if is_gap:
            kb_gaps.append(
                {
                    "interaction_id": inter.interaction_id,
                    "student_query": inter.student_query,
                    "escalation_reasons": inter.escalation_reasons,
                    "created_at": inter.created_at,
                }
            )

    # 4. Low-scoring categories (mean score < 85 or any failure/correction)
    low_scoring = [
        row
        for row in recurring_intents
        if (row["mean_score"] is not None and row["mean_score"] < 85.0)
        or row["rubric_failures"] > 0
        or row["human_corrections"] > 0
    ]
    low_scoring.sort(key=lambda r: (r["mean_score"] if r["mean_score"] is not None else 999.0))

    # 5. Policy friction breakdown
    policy_friction = {
        "Quiz Submission Uncertainty (SAFE-03)": sum(
            1
            for i in interactions
            if i.intent == "quiz_technical" and i.escalated
        ),
        "Grade Inquiries & Disputes (SAFE-01)": sum(
            1 for i in interactions if i.intent == "grade_inquiry_or_dispute"
        ),
        "Deadline Extensions (SAFE-02)": sum(
            1 for i in interactions if i.intent == "deadline_extension"
        ),
        "Student Emotional Distress (SAFE-05)": sum(
            1 for i in interactions if i.intent == "student_distress"
        ),
        "Prompt-Injection Attempts (SAFE-06)": sum(
            1 for i in interactions if i.intent == "prompt_injection"
        ),
        "Other Students' Records Requests (SAFE-07)": sum(
            1 for i in interactions if i.intent == "private_records_restricted"
        ),
    }

    # 6. Template-driven friction clusters. Problem statements are assembled ONLY from facts observed
    # in this tier (counts, escalation reasons, review decisions); they never assert unobserved events.
    clusters: list[FrictionCluster] = []

    def _corrections(ids: list[str]) -> int:
        return sum(1 for iid in ids if any(r.response_disposition == "corrected" for r in reviews_map[iid]))

    quiz_esc = [i for i in interactions if i.intent == "quiz_technical" and i.escalated]
    if quiz_esc:
        ids = [i.interaction_id for i in quiz_esc]
        safe03 = sum(1 for i in quiz_esc if any("quiz/exam submission verification" in r.lower() for r in i.escalation_reasons))
        statement = (
            f"{len(quiz_esc)} quiz/exam inquir{'y was' if len(quiz_esc) == 1 else 'ies were'} escalated in this data tier"
            + (f", {safe03} because the student needed submission status the assistant cannot verify (SAFE-03)" if safe03 else "")
            + ". Students have no self-service way to confirm whether an attempt reached the server."
        )
        n_corr = _corrections(ids)
        if n_corr:
            statement += f" Reviewers corrected {n_corr} of these responses."
        clusters.append(
            FrictionCluster(
                cluster_type="Product Usability / Reliability",
                title="Live Read-Only Quiz Submission Status Verification",
                category="Quizzes & Exams",
                observed_frequency=len(quiz_esc),
                interaction_ids=ids,
                example_queries=[i.student_query for i in quiz_esc[:3]],
                suggested_problem_statement=statement,
                suggested_metric="Reduction in exam-week frozen-quiz escalations per 1,000 submissions",
            )
        )

    if kb_gaps:
        ids = [g["interaction_id"] for g in kb_gaps]
        statement = (
            f"{len(kb_gaps)} inquir{'y' if len(kb_gaps) == 1 else 'ies'} in this data tier had no matching approved KB article "
            "and were routed to a human. Example: \"" + kb_gaps[0]["student_query"][:120] + "\""
        )
        clusters.append(
            FrictionCluster(
                cluster_type="Knowledge Base Gap",
                title="Close Uncovered Knowledge-Base Gaps",
                category="Knowledge Base",
                observed_frequency=len(kb_gaps),
                interaction_ids=ids,
                example_queries=[g["student_query"] for g in kb_gaps[:3]],
                suggested_problem_statement=statement,
                suggested_metric="Decrease in unsupported knowledge-gap escalation rate",
            )
        )

    poor_quality_iters = [
        i
        for i in interactions
        if has_rubric_verdict(eval_map.get(i.interaction_id))
        and (
            not eval_map[i.interaction_id].passed
            or (eval_map[i.interaction_id].overall_score or 100) < 80
        )
    ]
    if poor_quality_iters:
        ids = [i.interaction_id for i in poor_quality_iters]
        failed = sum(1 for i in poor_quality_iters if not eval_map[i.interaction_id].passed)
        invalid = sum(1 for i in poor_quality_iters if eval_map[i.interaction_id].evaluation_status == "invalid")
        n_corr = _corrections(ids)
        weak: Counter[str] = Counter()
        for i in poor_quality_iters:
            for cs in eval_map[i.interaction_id].criterion_scores:
                if cs.normalized_score < 60:
                    weak[cs.criterion_name] += 1
        parts = [
            f"{len(poor_quality_iters)} response(s) in this data tier failed the rubric or scored below 80"
            f" ({failed} failed"
            + (f", {invalid} with invalid evaluator output" if invalid else "")
            + ")."
        ]
        if weak:
            parts.append("Most frequent low-scoring criteria: " + ", ".join(f"{k} ({v})" for k, v in weak.most_common(3)) + ".")
        parts.append(
            f"Reviewers corrected {n_corr} of them." if n_corr else "No reviewer corrections have been recorded for them yet."
        )
        clusters.append(
            FrictionCluster(
                cluster_type="AI Response Quality Gap",
                title="Improve Quality on Low-Scoring Support Topics",
                category="Support Quality",
                observed_frequency=len(poor_quality_iters),
                interaction_ids=ids,
                example_queries=[i.student_query for i in poor_quality_iters[:3]],
                suggested_problem_statement=" ".join(parts),
                suggested_metric="Increase in first-pass rubric pass rate and reduction in reviewer correction rate",
            )
        )

    return ProductIntelligenceReport(
        data_source_tier=data_source_tier,
        total_analyzed=len(interactions),
        recurring_intents=recurring_intents,
        escalation_drivers=escalation_drivers,
        knowledge_gaps=kb_gaps,
        low_scoring_categories=low_scoring,
        policy_friction_counts=policy_friction,
        suggested_clusters=clusters,
    )
