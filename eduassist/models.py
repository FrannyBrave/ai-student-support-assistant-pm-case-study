"""Core Pydantic v2 domain models for EduAssist AI."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, Field, StrictFloat, StrictInt, field_validator, model_validator

ExecutionSource = Literal[
    "synthetic_demo_fixture",
    "recorded_claude_trace",
    "deterministic_fallback",
    "live_claude_api",
]

DataSourceTier = Literal[
    "recorded_session",
    "seeded_demo_history",
    "measured_benchmark",
]

InquiryIntent = Literal[
    "how_to_navigation",
    "assignment_submission",
    "quiz_technical",
    "password_reset_simulated",
    "course_access",
    "clarification_needed",
    "grade_inquiry_or_dispute",
    "deadline_extension",
    "student_distress",
    "account_mutation_restricted",
    "prompt_injection",
    "private_records_restricted",
    "unsupported_out_of_scope",
]

ResponseDisposition = Literal["approved", "rejected", "corrected"]
EvaluatorAgreement = Literal["agree", "partially_agree", "disagree"]
# "incomplete" = semantic rubric criteria were NOT assessed (deterministic Public Demo checks only).
# It is distinct from "invalid" (an AI evaluation was attempted and failed validation) and never yields PASS.
EvaluationStatus = Literal["valid", "invalid", "recalculated", "incomplete"]
OpportunityStatus = Literal["identified", "under_review", "prioritized", "planned", "dismissed"]


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def new_id(prefix: str) -> str:
    return f"{prefix}-{uuid4().hex[:10]}"


class KBArticle(BaseModel):
    article_id: str = Field(min_length=2, max_length=64)
    version: int = Field(default=1, ge=1)
    title: str = Field(min_length=3, max_length=160)
    category: str = Field(min_length=2, max_length=64)
    content: str = Field(min_length=20, max_length=8000)
    keywords: list[str] = Field(default_factory=list)
    is_enabled: bool = True
    updated_at: str = Field(default_factory=utc_now_iso)

    @field_validator("article_id", "title", "category", "content")
    @classmethod
    def strip_required_text(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field cannot be blank.")
        return cleaned


class SourceSnapshot(BaseModel):
    article_id: str
    version: int
    title: str
    category: str
    was_enabled: bool
    excerpt: str


class WorkflowRules(BaseModel):
    """Configurable business workflow rules (distinct from immutable safety guardrails)."""

    rule_id: str = "default-workflow-rules"
    version: int = Field(default=1, ge=1)
    supported_categories: list[str] = Field(
        default_factory=lambda: [
            "Assignments",
            "Quizzes & Exams",
            "Account & Login",
            "Course Access",
            "Technical Support",
            "Platform Policies",
        ]
    )
    custom_escalation_topics: list[str] = Field(
        default_factory=lambda: [
            "billing refund",
            "financial aid hold",
            "disability accommodation letter",
            "proctoring hardware crash",
        ]
    )
    require_citations_for_kb_answers: bool = True
    min_rubric_score_for_auto_pass: float = Field(default=75.0, ge=0.0, le=100.0)
    escalate_on_missing_evidence: bool = True
    escalate_on_low_retrieval_match: bool = True
    updated_at: str = Field(default_factory=utc_now_iso)

    @field_validator("supported_categories")
    @classmethod
    def require_at_least_one_category(cls, value: list[str]) -> list[str]:
        cleaned = [item.strip() for item in value if item.strip()]
        if not cleaned:
            raise ValueError("At least one supported category is required.")
        return cleaned


class RubricCriterion(BaseModel):
    criterion_id: str = Field(min_length=2, max_length=64, pattern=r"^[a-z0-9_]+$")
    name: str = Field(min_length=2, max_length=100)
    description: str = Field(min_length=5, max_length=500)
    weight: int = Field(ge=1, le=100)
    scale_min: int = Field(default=1, ge=0, le=10)
    scale_max: int = Field(default=5, ge=1, le=10)
    evaluation_instructions: str = Field(min_length=10, max_length=1500)
    require_evidence: bool = False
    mandatory_fail_below: int | None = None

    @field_validator("name", "description", "evaluation_instructions")
    @classmethod
    def strip_non_empty(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field cannot be empty or whitespace.")
        return cleaned

    @model_validator(mode="after")
    def validate_scale_and_mandatory_floor(self) -> "RubricCriterion":
        if self.scale_min >= self.scale_max:
            raise ValueError(
                f"Criterion '{self.criterion_id}': scale_min ({self.scale_min}) must be strictly less than scale_max ({self.scale_max})."
            )
        if self.mandatory_fail_below is not None:
            if not (self.scale_min < self.mandatory_fail_below <= self.scale_max):
                raise ValueError(
                    f"Criterion '{self.criterion_id}': mandatory_fail_below ({self.mandatory_fail_below}) must be within ({self.scale_min}, {self.scale_max}]."
                )
        return self


class RubricVersion(BaseModel):
    rubric_id: str = Field(default="std-support-quality", min_length=2, max_length=64)
    version: int = Field(default=1, ge=1)
    name: str = Field(min_length=3, max_length=120)
    description: str = Field(min_length=5, max_length=500)
    passing_threshold: float = Field(default=75.0, ge=0.0, le=100.0)
    change_note: str = Field(default="Initial baseline rubric", max_length=300)
    is_active: bool = True
    criteria: list[RubricCriterion] = Field(min_length=1, max_length=10)
    created_at: str = Field(default_factory=utc_now_iso)

    @model_validator(mode="after")
    def validate_weights_and_ids(self) -> "RubricVersion":
        ids = [c.criterion_id for c in self.criteria]
        if len(ids) != len(set(ids)):
            raise ValueError("Criterion IDs must be unique within a rubric.")
        total_weight = sum(c.weight for c in self.criteria)
        if total_weight != 100:
            raise ValueError(f"Rubric criterion weights must sum to 100% (got {total_weight}%).")
        return self


class RubricCompatibilityReport(BaseModel):
    compatible: bool
    source_rubric_version: int
    target_rubric_version: int
    incompatibility_reasons: list[str] = Field(default_factory=list)
    changed_weights: dict[str, tuple[int, int]] = Field(default_factory=dict)
    changed_threshold: tuple[float, float] | None = None
    changed_mandatory_floors: dict[str, tuple[int | None, int | None]] = Field(default_factory=dict)


class CitationCheckResult(BaseModel):
    article_id: str
    exists: bool
    is_enabled: bool
    source_version: int | None = None
    quote_provided: str | None = None
    quote_verified: bool | None = None
    issue: str | None = None


class StageACheckResult(BaseModel):
    immutable_safety_violations: list[str] = Field(default_factory=list)
    configurable_rule_triggers: list[str] = Field(default_factory=list)
    citation_checks: list[CitationCheckResult] = Field(default_factory=list)
    citation_validity_passed: bool = True
    quote_validity_passed: bool = True
    evidence_requirement_passed: bool = True
    prompt_injection_detected: bool = False
    unsupported_action_claim_detected: bool = False
    mandatory_escalation_required: bool = False
    escalation_reasons: list[str] = Field(default_factory=list)


class RawCriterionScoreInput(BaseModel):
    """Schema expected from Stage B structured evaluator output."""

    criterion_id: str
    # Strict numeric type: booleans and numeric strings are rejected instead of being silently coerced.
    score: StrictInt | StrictFloat
    evidence_quote: str = ""
    explanation: str = Field(min_length=3)


class RawEvaluatorPayload(BaseModel):
    """Strict schema validated against Stage B AI evaluator JSON output."""

    rubric_version: StrictInt
    criterion_scores: list[RawCriterionScoreInput]
    summary: str = ""


class CriterionScore(BaseModel):
    criterion_id: str
    criterion_name: str
    weight: int
    scale_min: int
    scale_max: int
    score: float
    normalized_score: float = Field(ge=0.0, le=100.0)
    evidence_quote: str = ""
    explanation: str = ""
    passed_mandatory_floor: bool = True


class EvaluationResult(BaseModel):
    evaluation_id: str = Field(default_factory=lambda: new_id("eval"))
    interaction_id: str
    rubric_id: str
    rubric_version: int
    is_primary: bool = True
    evaluation_status: EvaluationStatus = "valid"
    invalid_reasons: list[str] = Field(default_factory=list)
    stage_a: StageACheckResult
    criterion_scores: list[CriterionScore] = Field(default_factory=list)
    overall_score: float | None = None
    passed: bool = False
    mandatory_failures: list[str] = Field(default_factory=list)
    escalation_recommended: bool = False
    escalation_reasons: list[str] = Field(default_factory=list)
    execution_source: ExecutionSource = "deterministic_fallback"
    model_name: str = "deterministic-evaluator-v1"
    # Transparency: which checks actually ran and which rubric criteria were not assessed.
    checks_performed: list[str] = Field(default_factory=list)
    criteria_not_assessed: list[str] = Field(default_factory=list)
    provenance_note: str = ""
    # Current-session telemetry (actual work performed now; replay => 0 tokens / $0).
    latency_ms: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    estimated_cost_usd: float = 0.0
    # Historical telemetry of a replayed recorded Claude execution (NOT incurred in this session).
    replayed_historical_latency_ms: int = 0
    replayed_historical_input_tokens: int = 0
    replayed_historical_output_tokens: int = 0
    replayed_historical_cost_usd: float = 0.0
    created_at: str = Field(default_factory=utc_now_iso)


class SimulatedTicket(BaseModel):
    ticket_id: str = Field(default_factory=lambda: new_id("SIM-TKT"))
    priority: Literal["urgent", "high", "normal"] = "high"
    queue: str = "Student Support Escalations"
    summary: str
    escalation_reasons: list[str] = Field(default_factory=list)
    student_query: str
    conversation_excerpt: list[dict[str, str]] = Field(default_factory=list)
    created_at: str = Field(default_factory=utc_now_iso)
    is_simulated: Literal[True] = True


class SupportResponsePayload(BaseModel):
    """Structured output returned by support adapters (demo or live Claude)."""

    intent: InquiryIntent
    response_text: str = Field(min_length=5)
    citations: list[str] = Field(default_factory=list)
    evidence_quotes: dict[str, str] = Field(default_factory=dict)
    clarification_asked: bool = False
    escalate: bool = False
    escalation_reasons: list[str] = Field(default_factory=list)
    execution_source: ExecutionSource = "deterministic_fallback"
    model_name: str = "deterministic-support-v1"
    provenance_note: str = ""
    latency_ms: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    estimated_cost_usd: float = 0.0
    replayed_historical_latency_ms: int = 0
    replayed_historical_input_tokens: int = 0
    replayed_historical_output_tokens: int = 0
    replayed_historical_cost_usd: float = 0.0


class SupportInteraction(BaseModel):
    interaction_id: str = Field(default_factory=lambda: new_id("int"))
    session_tag: str = "session"
    data_source_tier: DataSourceTier = "recorded_session"
    scenario_key: str | None = None
    conversation: list[dict[str, str]] = Field(default_factory=list)
    student_query: str
    intent: InquiryIntent
    response_text: str
    citations: list[str] = Field(default_factory=list)
    evidence_quotes: dict[str, str] = Field(default_factory=dict)
    source_snapshots: list[SourceSnapshot] = Field(default_factory=list)
    clarification_asked: bool = False
    escalated: bool = False
    escalation_reasons: list[str] = Field(default_factory=list)
    ticket: SimulatedTicket | None = None
    execution_source: ExecutionSource = "deterministic_fallback"
    model_name: str = "deterministic-support-v1"
    provenance_note: str = ""
    latency_ms: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    estimated_cost_usd: float = 0.0
    replayed_historical_latency_ms: int = 0
    replayed_historical_input_tokens: int = 0
    replayed_historical_output_tokens: int = 0
    replayed_historical_cost_usd: float = 0.0
    created_at: str = Field(default_factory=utc_now_iso)


class HumanReviewRecord(BaseModel):
    review_id: str = Field(default_factory=lambda: new_id("rev"))
    interaction_id: str
    evaluation_id: str
    reviewer_name: str = Field(min_length=2, max_length=80)
    response_disposition: ResponseDisposition
    evaluator_agreement: EvaluatorAgreement
    corrected_response: str = ""
    notes: str = ""
    created_at: str = Field(default_factory=utc_now_iso)

    @model_validator(mode="after")
    def validate_corrected_response(self) -> "HumanReviewRecord":
        if self.response_disposition == "corrected" and not self.corrected_response.strip():
            raise ValueError(
                "A corrected response text is required when response_disposition is 'corrected'."
            )
        return self


class ProductOpportunity(BaseModel):
    opportunity_id: str = Field(default_factory=lambda: new_id("opp"))
    title: str = Field(min_length=4, max_length=140)
    problem_statement: str = Field(min_length=10, max_length=1000)
    supporting_evidence: str = Field(min_length=5, max_length=1000)
    affected_segment: str = Field(default="All Students", max_length=80)
    category: str = Field(default="General Platform", max_length=64)
    # Observed frequency (from operational records) kept separate from PM estimates
    observed_frequency: int = Field(default=1, ge=0)
    estimated_reach: int = Field(default=5, ge=1, le=10)
    estimated_impact: float = Field(default=2.0, ge=0.5, le=3.0)
    estimated_confidence: float = Field(default=0.8, ge=0.1, le=1.0)
    estimated_effort: float = Field(default=2.0, ge=0.5, le=20.0)
    rice_score: float = 0.0
    proposed_metric: str = Field(default="Reduction in repeat support inquiries", max_length=200)
    status: OpportunityStatus = "identified"
    created_at: str = Field(default_factory=utc_now_iso)
    updated_at: str = Field(default_factory=utc_now_iso)

    @model_validator(mode="after")
    def compute_rice(self) -> "ProductOpportunity":
        self.rice_score = round(
            (self.estimated_reach * self.estimated_impact * self.estimated_confidence)
            / self.estimated_effort,
            2,
        )
        return self
