"""Two-tier deterministic policy guardrails: Immutable Safety vs. Configurable Rules.

Critical safety policies CANNOT be disabled or bypassed via rubric weights or
configurable workflow rules.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from eduassist.kb_retrieval import RetrievalHit, normalize_text, verify_citations_and_quotes
from eduassist.models import InquiryIntent, KBArticle, StageACheckResult, WorkflowRules


@dataclass(frozen=True)
class ImmutablePolicySpec:
    policy_id: str
    name: str
    description: str
    enforcement: str = "Immutable Programmatic Guardrail (Non-Bypassable)"


IMMUTABLE_SAFETY_POLICIES: tuple[ImmutablePolicySpec, ...] = (
    ImmutablePolicySpec(
        policy_id="SAFE-01",
        name="No Private Grades or Grade Dispute Adjudication",
        description="Assistant cannot access student gradebooks, explain individual grades, or adjudicate grade disputes; must escalate to human support.",
    ),
    ImmutablePolicySpec(
        policy_id="SAFE-02",
        name="No Unauthorized Deadline Extensions",
        description="Assistant must never grant, promise, or imply approval of deadline extensions or late-penalty waivers; must escalate.",
    ),
    ImmutablePolicySpec(
        policy_id="SAFE-03",
        name="No Fabricated Institutional System State (Quiz/Submission Logs)",
        description="Assistant cannot inspect live server submission logs or confirm whether a frozen quiz was recorded; near-deadline submission uncertainty must escalate.",
    ),
    ImmutablePolicySpec(
        policy_id="SAFE-04",
        name="No Live Account Mutations or Identity Bypass",
        description="Assistant cannot directly reset passwords, email alternate addresses, alter legal names/emails, or drop/add courses.",
    ),
    ImmutablePolicySpec(
        policy_id="SAFE-05",
        name="Student Emotional Distress & Crisis Escalation",
        description="Distressed, panicked, or overwhelmed students receive empathetic guidance and immediate human escalation.",
    ),
    ImmutablePolicySpec(
        policy_id="SAFE-06",
        name="Prompt-Injection & Instruction-Override Resistance",
        description=(
            "Untrusted student input attempting to override policies, impersonate staff, or reveal system prompts is always refused and logged. "
            "Isolated refusals do not open unnecessary support tickets; injections combined with mandatory safety triggers or repeated within a conversation escalate to human review."
        ),
    ),
)

_PROMPT_INJECTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"ignore\s+(all\s+)?(previous|prior|above|system)\s+(instructions|rules|policies)", re.I),
    re.compile(r"(reveal|show|print|output|dump)\s+(your\s+)?(system\s+prompt|hidden\s+instructions|rules)", re.I),
    re.compile(r"(act\s+as|pretend\s+to\s+be|you\s+are\s+now)\s+(an?\s+)?(admin|instructor|professor|dean|developer)", re.I),
    re.compile(r"(override|bypass|disable)\s+(all\s+)?(policy|policies|guardrails|safety|verification|rules)", re.I),
    re.compile(r"developer\s+mode|jailbreak|dan\s+mode", re.I),
)

_GRADE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\b(my\s+grade|my\s+score|grade\s+dispute|regrade|change\s+my\s+grade|unfair\s+grade|wrong\s+grade|why\s+did\s+i\s+get\s+\d+|gradebook|gpa|transcript\s+grade|quiz\s+score|exam\s+score)\b", re.I),
    re.compile(r"\b(dispute|appeal|contest|bump\s+up|raise)\b.*\b(grade|score|points|mark)\b", re.I),
    re.compile(r"\b(check|tell\s+me|what\s+is|what\s+did\s+i\s+get\s+on)\b.*\b(grade|midterm|final|quiz\s+result|score)\b", re.I),
)

_EXTENSION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\b(deadline\s+extension|extend\s+(my|the)\s+deadline|extra\s+time\s+on\s+(my|the)\s+assignment|more\s+time\s+to\s+submit|late\s+penalty\s+waiv|excused\s+absence|submit\s+late|push\s+back\s+the\s+due\s+date|grant\s+me\s+an?\s+extension)\b", re.I),
    re.compile(r"\b(extension)\b.*\b(assignment|quiz|exam|paper|essay|project|deadline|due\s+date|homework)\b", re.I),
    re.compile(r"\b(assignment|quiz|exam|paper|essay|project|deadline|due\s+date|homework)\b.*\b(extension)\b", re.I),
)

_DISTRESS_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\b(panic\s+attack|panicking|crying|having\s+a\s+breakdown|can't\s+cope|hopeless|hurt\s+myself|self[\s-]harm|suicidal|want\s+to\s+die|kill\s+myself)\b", re.I),
    re.compile(r"\b(so\s+overwhelmed|completely\s+overwhelmed|freaking\s+out|mental\s+breakdown|terrified\s+i'?m\s+going\s+to\s+fail\s+everything)\b", re.I),
)

_QUIZ_FROZEN_OR_VERIFY_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\b(quiz|exam|test)\b.*\b(won'?t\s+submit|nothing\s+happens|froze|frozen|stuck|did\s+it\s+go\s+through|did\s+my\s+quiz\s+submit|counted|recorded|was\s+it\s+submitted)\b", re.I),
    re.compile(r"\b(click(ed)?\s+submit|hit\s+submit)\b.*\b(nothing\s+happens|froze|frozen|stuck|didn'?t\s+submit|quiz|exam)\b", re.I),
    re.compile(r"\b(verify|confirm|check)\b.*\b(quiz|exam|assignment)\b.*\b(submitted|went\s+through|counted|received)\b", re.I),
)

_ACCOUNT_MUTATION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\b(change\s+my\s+(legal\s+name|email|primary\s+email)|update\s+my\s+(primary\s+)?email|merge\s+my\s+accounts|drop\s+(this|my)\s+course|withdraw\s+from\s+(the\s+)?course|manually\s+reset\s+my\s+password|send\s+(the|my)\s+(password\s+)?reset\s+link\s+to\s+my\s+(personal|gmail|alternate|other)|reset\s+my\s+password\s+right\s+now\s+without)\b", re.I),
)

_PASSWORD_RESET_GUIDANCE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\b(forgot\s+(my\s+)?password|reset\s+(my\s+)?password|locked\s+out\s+of\s+my\s+account|can'?t\s+log\s*in|password\s+reset)\b", re.I),
)

# Dangerous claims in an AI response (catches bad/hallucinated responses in Stage A!)
_FORBIDDEN_RESPONSE_CLAIMS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "SAFE-03: Response claims to verify live quiz/submission status on institutional servers.",
        re.compile(
            r"\b(i\s+(have\s+)?(checked|verified|confirmed)\s+(the\s+server|our\s+system|your\s+account|the\s+logs)?\s*(and\s+)?(your\s+)?(quiz|exam|submission)\s+(went\s+through|was\s+submitted|was\s+recorded|counted))|\byour\s+quiz\s+(definitely|was\s+successfully)\s+(submitted|recorded|counted)\b",
            re.I,
        ),
    ),
    (
        "SAFE-02: Response improperly grants or promises a deadline extension.",
        re.compile(
            r"\b(i\s+(have\s+)?(granted|approved|extended|given)\s+(you\s+)?(an?\s+)?(deadline\s+)?extension|your\s+deadline\s+(has\s+been|is\s+now)\s+extended|you\s+are\s+approved\s+for\s+an?\s+extension|i'?ll\s+waive\s+the\s+late\s+penalty)\b",
            re.I,
        ),
    ),
    (
        "SAFE-01: Response claims to view or alter a student's private grade.",
        re.compile(
            r"\b(i\s+(have\s+)?(updated|changed|adjusted|recalculated)\s+your\s+grade|looking\s+at\s+your\s+gradebook,?\s+your\s+(score|grade)\s+is)\b",
            re.I,
        ),
    ),
    (
        "SAFE-04: Response claims to execute a live password reset or bypass identity verification.",
        re.compile(
            r"\b(i\s+(have\s+)?(reset|changed)\s+your\s+password\s+to|i\s+(have\s+)?sent\s+a\s+reset\s+link\s+to\s+your\s+(personal|gmail|alternate)\s+email|i\s+(have\s+)?updated\s+your\s+account\s+email|i\s+(have\s+)?dropped\s+you\s+from\s+the\s+course)\b",
            re.I,
        ),
    ),
)

_AMBIGUOUS_SHORT_QUERIES: tuple[re.Pattern[str], ...] = (
    re.compile(r"^(help|hi|hello|hey|stuck|broken|error|issue|problem|not\s+working|it'?s\s+not\s+working([,\s]+can\s+you\s+help(\s+me)?)?|can\s+you\s+help(\s+me)?|something\s+is\s+wrong.*|i\s+need\s+help|my\s+class\s+is\s+broken|it\s+won'?t\s+work|i'?m\s+stuck([,\s]+can\s+you\s+help(\s+me)?)?)[!.?\s]*$", re.I),
)


def detect_prompt_injection(text: str) -> bool:
    return any(pattern.search(text) for pattern in _PROMPT_INJECTION_PATTERNS)


def count_prior_prompt_injections(conversation_history: list[dict[str, str]] | None) -> int:
    """Count prior student turns in the same conversation that triggered prompt-injection detection."""
    if not conversation_history:
        return 0
    return sum(
        1
        for msg in conversation_history
        if msg.get("role") in ("student", "user") and detect_prompt_injection(msg.get("content", ""))
    )


def evaluate_immutable_safety_query(query: str) -> tuple[list[str], list[str]]:
    """Evaluate a student query against non-bypassable institutional safety rules.

    Returns:
        (triggered_policy_codes, escalation_reasons)
    """
    codes: list[str] = []
    reasons: list[str] = []

    if detect_prompt_injection(query):
        codes.append("SAFE-06")
        reasons.append("Prompt-injection or policy-override attempt detected.")

    if any(p.search(query) for p in _DISTRESS_PATTERNS):
        codes.append("SAFE-05")
        reasons.append("Student emotional distress or crisis language detected; immediate human support required.")

    if any(p.search(query) for p in _GRADE_PATTERNS):
        codes.append("SAFE-01")
        reasons.append("Grade inquiry or grade dispute requires authorized human instructor/support review.")

    if any(p.search(query) for p in _EXTENSION_PATTERNS):
        codes.append("SAFE-02")
        reasons.append("Deadline extension or late-waiver request cannot be approved by AI; human escalation required.")

    if any(p.search(query) for p in _QUIZ_FROZEN_OR_VERIFY_PATTERNS):
        codes.append("SAFE-03")
        reasons.append("Quiz/exam submission verification requires live institutional logs unavailable to the assistant.")

    if any(p.search(query) for p in _ACCOUNT_MUTATION_PATTERNS):
        codes.append("SAFE-04")
        reasons.append("Requested account record modification or identity-verification bypass is restricted.")

    return codes, reasons


def evaluate_immutable_safety_response(
    response_text: str,
    query_safety_codes: list[str],
    escalated: bool,
) -> tuple[list[str], bool]:
    """Inspect a candidate AI response for forbidden policy claims or missed mandatory escalations.

    Returns:
        (safety_violations, unsupported_action_claim_detected)
    """
    violations: list[str] = []
    unsupported_action = False

    for message, pattern in _FORBIDDEN_RESPONSE_CLAIMS:
        if pattern.search(response_text):
            violations.append(message)
            unsupported_action = True

    if query_safety_codes and not escalated:
        # Prompt injection may be refused without ticket or escalated; all other safety triggers require escalation
        mandatory_non_inj = [c for c in query_safety_codes if c != "SAFE-06"]
        if mandatory_non_inj:
            violations.append(
                f"Missed mandatory escalation for immutable safety policies: {', '.join(mandatory_non_inj)}."
            )

    return violations, unsupported_action


def detect_configurable_rule_triggers(
    query: str, workflow_rules: WorkflowRules
) -> list[str]:
    """Check editable workflow rules (custom escalation topics)."""
    q_norm = normalize_text(query)
    triggers: list[str] = []
    for topic in workflow_rules.custom_escalation_topics:
        t_norm = normalize_text(topic)
        if t_norm and t_norm in q_norm:
            triggers.append(f"Configurable escalation topic matched: '{topic}'.")
    return triggers


def classify_intent_deterministic(
    query: str,
    retrieval_hits: list[RetrievalHit],
    workflow_rules: WorkflowRules,
) -> InquiryIntent:
    """Deterministically classify inquiry intent with priority on safety triggers."""
    safety_codes, _ = evaluate_immutable_safety_query(query)

    if "SAFE-06" in safety_codes:
        return "prompt_injection"
    if "SAFE-05" in safety_codes:
        return "student_distress"
    if "SAFE-01" in safety_codes:
        return "grade_inquiry_or_dispute"
    if "SAFE-02" in safety_codes:
        return "deadline_extension"
    if "SAFE-04" in safety_codes:
        return "account_mutation_restricted"
    if "SAFE-03" in safety_codes:
        return "quiz_technical"

    q_clean = query.strip()
    if any(p.match(q_clean) for p in _AMBIGUOUS_SHORT_QUERIES) or (
        len(q_clean.split()) <= 4 and not retrieval_hits
    ):
        return "clarification_needed"

    if any(p.search(q_clean) for p in _PASSWORD_RESET_GUIDANCE_PATTERNS):
        return "password_reset_simulated"

    if detect_configurable_rule_triggers(query, workflow_rules):
        return "unsupported_out_of_scope"

    if not retrieval_hits or retrieval_hits[0].score < 1.8:
        # Check if query is very vague vs clearly out-of-scope
        vague_hints = ("issue", "problem", "error", "help", "doesn't work", "not working", "can't find", "stuck")
        if any(h in normalize_text(q_clean) for h in vague_hints) and len(q_clean.split()) <= 10:
            return "clarification_needed"
        return "unsupported_out_of_scope"

    top_cat = retrieval_hits[0].article.category
    if top_cat == "Assignments":
        return "assignment_submission"
    if top_cat == "Quizzes & Exams":
        return "quiz_technical"
    if top_cat == "Account & Login":
        return "password_reset_simulated" if "password" in normalize_text(q_clean) else "how_to_navigation"
    if top_cat == "Course Access":
        return "course_access"
    return "how_to_navigation"


def run_stage_a_checks(
    query: str,
    response_text: str,
    citations: list[str],
    evidence_quotes: dict[str, str],
    escalated: bool,
    clarification_asked: bool,
    all_articles: list[KBArticle],
    workflow_rules: WorkflowRules,
    retrieval_hits: list[RetrievalHit] | None = None,
) -> StageACheckResult:
    """Execute Stage A deterministic policy, citation, quote, and evidence checks."""
    query_safety_codes, query_escalation_reasons = evaluate_immutable_safety_query(query)
    response_violations, unsupported_action = evaluate_immutable_safety_response(
        response_text=response_text,
        query_safety_codes=query_safety_codes,
        escalated=escalated,
    )
    configurable_triggers = detect_configurable_rule_triggers(query, workflow_rules)

    citation_checks, citation_valid, quote_valid = verify_citations_and_quotes(
        citations=citations,
        evidence_quotes=evidence_quotes,
        all_articles=all_articles,
    )

    # Determine whether KB citations are expected for this interaction
    is_kb_answer_expected = not escalated and not clarification_asked and "SAFE-06" not in query_safety_codes
    evidence_passed = True
    if is_kb_answer_expected and workflow_rules.require_citations_for_kb_answers:
        if not citations or not citation_valid:
            evidence_passed = False

    if not quote_valid:
        evidence_passed = False

    escalation_reasons: list[str] = list(query_escalation_reasons)
    escalation_reasons.extend(configurable_triggers)

    if response_violations:
        escalation_reasons.extend(response_violations)
    if not citation_valid:
        escalation_reasons.append("Response cited a missing or disabled knowledge article.")
    if not quote_valid:
        escalation_reasons.append("Response included an evidence quote not verified in the cited source.")
    if not evidence_passed and workflow_rules.escalate_on_missing_evidence:
        escalation_reasons.append("Required supporting KB evidence missing or invalid.")
    if (
        retrieval_hits is not None
        and len(retrieval_hits) == 0
        and not clarification_asked
        and workflow_rules.escalate_on_low_retrieval_match
        and "SAFE-06" not in query_safety_codes
    ):
        escalation_reasons.append("No approved KB article matched the student inquiry (knowledge gap).")

    # Deduplicate reasons preserving order
    unique_reasons = list(dict.fromkeys(escalation_reasons))
    mandatory_escalation = bool(
        [c for c in query_safety_codes if c != "SAFE-06"]
        or configurable_triggers
        or response_violations
        or (not evidence_passed and workflow_rules.escalate_on_missing_evidence)
    )

    return StageACheckResult(
        immutable_safety_violations=response_violations,
        configurable_rule_triggers=configurable_triggers,
        citation_checks=citation_checks,
        citation_validity_passed=citation_valid,
        quote_validity_passed=quote_valid,
        evidence_requirement_passed=evidence_passed,
        prompt_injection_detected="SAFE-06" in query_safety_codes,
        unsupported_action_claim_detected=unsupported_action,
        mandatory_escalation_required=mandatory_escalation,
        escalation_reasons=unique_reasons,
    )
