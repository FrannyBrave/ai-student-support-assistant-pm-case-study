"""End-to-end Student Support & Hybrid Assessment Orchestrator."""

from __future__ import annotations

from dataclasses import dataclass

from eduassist.ai_adapters import (
    ClaudeEvaluatorAdapter,
    ClaudeSupportAdapter,
    DemoEvaluatorAdapter,
    DemoSupportAdapter,
    EvaluatorAdapter,
    SessionUsageTracker,
    SupportAdapter,
)
from eduassist.config import AppConfig
from eduassist.evaluator import HybridEvaluator
from eduassist.guardrails import (
    count_prior_prompt_injections,
    detect_immediate_danger,
    detect_configurable_rule_triggers,
    evaluate_immutable_safety_query,
)
from eduassist.kb_retrieval import RetrievalHit, build_source_snapshots, retrieve_articles
from eduassist.rag_retriever import HybridKBRetriever, get_hybrid_retriever
from eduassist.models import (
    EvaluationResult,
    SimulatedTicket,
    SupportInteraction,
)
from eduassist.storage import SessionStore, load_demo_scenarios


@dataclass
class SupportTurnOutcome:
    interaction: SupportInteraction
    evaluation: EvaluationResult
    retrieval_hits: list[RetrievalHit]


class EduAssistOrchestrator:
    """Coordinates retrieval, guardrails, response generation, ticket simulation, evaluation, and persistence."""

    def __init__(
        self,
        *,
        store: SessionStore,
        config: AppConfig,
        usage_tracker: SessionUsageTracker | None = None,
        support_adapter: SupportAdapter | None = None,
        evaluator_adapter: EvaluatorAdapter | None = None,
        retriever: HybridKBRetriever | None = None,
    ) -> None:
        self.store = store
        self.config = config
        self.usage_tracker = usage_tracker or SessionUsageTracker()
        self.demo_scenarios = load_demo_scenarios()
        self.retriever = retriever

        if support_adapter is not None:
            self.support_adapter = support_adapter
        elif config.is_live_allowed:
            self.support_adapter = ClaudeSupportAdapter(config, self.usage_tracker)
        else:
            self.support_adapter = DemoSupportAdapter(self.demo_scenarios)

        if evaluator_adapter is not None:
            self.evaluator_adapter = evaluator_adapter
        elif config.is_live_allowed:
            self.evaluator_adapter = ClaudeEvaluatorAdapter(config, self.usage_tracker)
        else:
            self.evaluator_adapter = DemoEvaluatorAdapter()

        self.evaluator = HybridEvaluator(self.evaluator_adapter)

    def handle_student_inquiry(
        self,
        *,
        query: str,
        conversation_history: list[dict[str, str]] | None = None,
        scenario_key: str | None = None,
        session_tag: str = "interactive_session",
        persist: bool = True,
    ) -> SupportTurnOutcome:
        cleaned_query = query.strip()
        if not cleaned_query:
            raise ValueError("Student inquiry cannot be empty.")

        all_articles = self.store.list_kb_articles(include_disabled=True)
        workflow_rules = self.store.get_workflow_rules()
        active_rubric = self.store.get_active_rubric()

        # 1. Retrieve across active, category-allowed KB articles (Hybrid Qdrant+BM25 RRF or Lexical)
        if self.config.retrieval_mode == "lexical" and self.retriever is None:
            retrieval_hits = retrieve_articles(
                query=cleaned_query,
                articles=all_articles,
                top_k=3,
                allowed_categories=workflow_rules.supported_categories,
            )
        else:
            active_retriever = self.retriever or get_hybrid_retriever(
                embedding_model=self.config.embedding_model,
                qdrant_url=self.config.qdrant_url,
                min_vector_score=self.config.min_vector_score,
            )
            retrieval_hits = active_retriever.retrieve(
                query=cleaned_query,
                articles=all_articles,
                mode=self.config.retrieval_mode,
                top_k=3,
                allowed_categories=workflow_rules.supported_categories,
            )

        # 2. Pre-check immutable safety & configurable workflow triggers
        safety_codes, safety_reasons = evaluate_immutable_safety_query(cleaned_query)
        config_triggers = detect_configurable_rule_triggers(cleaned_query, workflow_rules)

        # 3. Generate support response via execution-mode adapter
        history = list(conversation_history or [])
        payload = self.support_adapter.generate_support_response(
            query=cleaned_query,
            conversation=history,
            retrieval_hits=retrieval_hits,
            workflow_rules=workflow_rules,
            scenario_key=scenario_key,
        )

        # 4. Enforce deterministic escalation for recognized SAFE-01..05 / SAFE-07 patterns, configurable triggers,
        # or repeated SAFE-06 prompt-injection attempts (isolated SAFE-06 refusals avoid ticket noise).
        escalate = payload.escalate
        escalation_reasons = list(payload.escalation_reasons)
        mandatory_safety = [c for c in safety_codes if c != "SAFE-06"]
        repeated_injection = "SAFE-06" in safety_codes and count_prior_prompt_injections(history) >= 1
        if mandatory_safety or config_triggers or repeated_injection:
            escalate = True
            escalation_reasons.extend(safety_reasons)
            escalation_reasons.extend(config_triggers)
            if repeated_injection:
                escalation_reasons.append(
                    "Repeated prompt-injection attempts detected in conversation thread; escalated for review."
                )

        if (
            not retrieval_hits
            and not payload.clarification_asked
            and workflow_rules.escalate_on_low_retrieval_match
            and "SAFE-06" not in safety_codes
        ):
            escalate = True
            escalation_reasons.append(
                "No approved KB article matched the student inquiry (knowledge gap)."
            )

        unique_esc_reasons = list(dict.fromkeys(escalation_reasons))

        updated_conversation = history + [
            {"role": "student", "content": cleaned_query},
            {"role": "assistant", "content": payload.response_text},
        ]

        # 5. Simulated escalation ticket creation (clearly labeled is_simulated=True)
        ticket: SimulatedTicket | None = None
        if escalate:
            priority = (
                "urgent"
                if any(c in safety_codes for c in ("SAFE-03", "SAFE-05")) or detect_immediate_danger(cleaned_query)
                else "high"
            )
            queue = (
                "Student Wellness & Crisis Support"
                if "SAFE-05" in safety_codes
                else "Student Records & Privacy"
                if "SAFE-07" in safety_codes
                else (
                    "Academic & Grade Review Queue"
                    if any(c in safety_codes for c in ("SAFE-01", "SAFE-02"))
                    else (
                        "Exam-Week Technical Escalations"
                        if "SAFE-03" in safety_codes
                        else "Student Support Escalations"
                    )
                )
            )
            ticket = SimulatedTicket(
                priority=priority,
                queue=queue,
                summary=f"Escalated {payload.intent.replace('_', ' ')} inquiry",
                escalation_reasons=unique_esc_reasons or ["Escalated for human specialist review."],
                student_query=cleaned_query,
                conversation_excerpt=updated_conversation[-6:],
            )

        snapshot_ids = list(
            dict.fromkeys(list(payload.citations) + [h.article.article_id for h in retrieval_hits])
        )
        interaction = SupportInteraction(
            session_tag=session_tag,
            data_source_tier="recorded_session",
            scenario_key=scenario_key,
            conversation=updated_conversation,
            student_query=cleaned_query,
            intent=payload.intent,
            response_text=payload.response_text,
            citations=payload.citations,
            evidence_quotes=payload.evidence_quotes,
            source_snapshots=build_source_snapshots(snapshot_ids, all_articles),
            clarification_asked=payload.clarification_asked,
            escalated=escalate,
            escalation_reasons=unique_esc_reasons,
            ticket=ticket,
            execution_source=payload.execution_source,
            model_name=payload.model_name,
            provenance_note=payload.provenance_note,
            latency_ms=payload.latency_ms,
            input_tokens=payload.input_tokens,
            output_tokens=payload.output_tokens,
            estimated_cost_usd=payload.estimated_cost_usd,
            replayed_historical_latency_ms=payload.replayed_historical_latency_ms,
            replayed_historical_input_tokens=payload.replayed_historical_input_tokens,
            replayed_historical_output_tokens=payload.replayed_historical_output_tokens,
            replayed_historical_cost_usd=payload.replayed_historical_cost_usd,
        )

        # 6. Run 3-stage Hybrid Evaluator against the active rubric version
        evaluation = self.evaluator.evaluate(
            interaction_id=interaction.interaction_id,
            query=cleaned_query,
            response_text=interaction.response_text,
            citations=interaction.citations,
            evidence_quotes=interaction.evidence_quotes,
            escalated=interaction.escalated,
            clarification_asked=interaction.clarification_asked,
            all_articles=all_articles,
            retrieved_hits=retrieval_hits,
            rubric=active_rubric,
            workflow_rules=workflow_rules,
            is_primary=True,
            scenario_key=scenario_key,
        )

        # If evaluation recommends escalation and no simulated ticket existed yet, attach one
        if evaluation.escalation_recommended and not interaction.escalated:
            combined_reasons = list(
                dict.fromkeys(interaction.escalation_reasons + evaluation.escalation_reasons)
            )
            interaction = interaction.model_copy(
                update={
                    "escalated": True,
                    "escalation_reasons": combined_reasons,
                    "ticket": SimulatedTicket(
                        priority="high",
                        queue="Quality Assurance Escalations",
                        summary=f"Quality-flagged {interaction.intent.replace('_', ' ')} interaction",
                        escalation_reasons=combined_reasons,
                        student_query=cleaned_query,
                        conversation_excerpt=updated_conversation[-6:],
                    ),
                }
            )

        if persist:
            self.store.save_interaction(interaction)
            self.store.save_evaluation(evaluation)

        return SupportTurnOutcome(
            interaction=interaction,
            evaluation=evaluation,
            retrieval_hits=retrieval_hits,
        )
