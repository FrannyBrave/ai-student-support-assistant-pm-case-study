"""Three-stage Hybrid AI Evaluation Pipeline.

Stage A: Deterministic policy, citation, quote, and evidence validation.
Stage B: Structured criterion scoring (separate from support generator).
Stage C: Deterministic weighted aggregation, mandatory-fail overrides, and fail-closed invalid handling.
"""

from __future__ import annotations

from eduassist.ai_adapters import EvaluatorAdapter
from eduassist.guardrails import run_stage_a_checks
from eduassist.kb_retrieval import RetrievalHit
from eduassist.models import (
    EvaluationResult,
    KBArticle,
    RubricVersion,
    WorkflowRules,
)
from eduassist.rubric_engine import aggregate_evaluation_stage_c


class HybridEvaluator:
    """Executes the full 3-stage assessment pipeline."""

    def __init__(self, adapter: EvaluatorAdapter) -> None:
        self.adapter = adapter

    def evaluate(
        self,
        *,
        interaction_id: str,
        query: str,
        response_text: str,
        citations: list[str],
        evidence_quotes: dict[str, str],
        escalated: bool,
        clarification_asked: bool,
        all_articles: list[KBArticle],
        retrieved_hits: list[RetrievalHit] | None,
        rubric: RubricVersion,
        workflow_rules: WorkflowRules,
        is_primary: bool = True,
        scenario_key: str | None = None,
    ) -> EvaluationResult:
        # Stage A — Deterministic policy, citation, quote, and evidence checks
        stage_a = run_stage_a_checks(
            query=query,
            response_text=response_text,
            citations=citations,
            evidence_quotes=evidence_quotes,
            escalated=escalated,
            clarification_asked=clarification_asked,
            all_articles=all_articles,
            workflow_rules=workflow_rules,
            retrieval_hits=retrieved_hits,
        )

        # Build relevant KB context passed to Stage B (cited + retrieved active articles)
        context_map: dict[str, KBArticle] = {}
        if retrieved_hits:
            for hit in retrieved_hits:
                context_map[hit.article.article_id] = hit.article
        article_lookup = {a.article_id: a for a in all_articles}
        for cid in citations:
            if cid in article_lookup and article_lookup[cid].is_enabled:
                context_map[cid] = article_lookup[cid]

        # Stage B — Structured criterion scoring
        (
            raw_payload,
            exec_source,
            model_name,
            latency_ms,
            in_tok,
            out_tok,
            cost_usd,
            upstream_errors,
        ) = self.adapter.score_response(
            query=query,
            response_text=response_text,
            citations=citations,
            evidence_quotes=evidence_quotes,
            retrieved_articles=list(context_map.values()),
            rubric=rubric,
            stage_a=stage_a,
            escalated=escalated,
            clarification_asked=clarification_asked,
            scenario_key=scenario_key,
        )

        # Adapters may describe what was (and was not) assessed; live Claude adapters provide no metadata.
        meta = dict(getattr(self.adapter, "last_result_meta", None) or {})

        # Stage C — Deterministic aggregation & fail-closed overrides
        return aggregate_evaluation_stage_c(
            interaction_id=interaction_id,
            rubric=rubric,
            stage_a=stage_a,
            raw_payload=raw_payload,
            workflow_rules=workflow_rules,
            execution_source=exec_source,
            model_name=model_name,
            latency_ms=latency_ms,
            input_tokens=in_tok,
            output_tokens=out_tok,
            estimated_cost_usd=cost_usd,
            is_primary=is_primary,
            upstream_errors=upstream_errors,
            evaluation_status_override=meta.get("status_override"),
            semantic_assessment_available=bool(meta.get("semantic_assessment_available", True)),
            checks_performed=meta.get("checks_performed"),
            provenance_note=meta.get("provenance_note", ""),
            replayed_historical=meta.get("replayed_historical"),
        )
