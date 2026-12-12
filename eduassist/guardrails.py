"""Two-tier deterministic policy guardrails: fixed safety policies vs. configurable workflow rules.

The safety policies below are fixed in code: they cannot be disabled through rubric weights,
thresholds, criteria, or workflow toggles. Their *detection* is pattern-based (regular
expressions over the student inquiry and the candidate response). When a recognized pattern
triggers, enforcement is deterministic. Detection coverage is NOT comprehensive: paraphrases,
other languages, or obfuscated text outside the recognized patterns may not trigger, so in
live mode these rules are supplemented by best-effort model instructions and by human review.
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
    enforcement: str = "Fixed policy; deterministic enforcement when a recognized pattern triggers (detection is pattern-based, not exhaustive)"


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
            "Recognized attempts to override policies, impersonate staff, or reveal system prompts are refused and logged. "
            "Isolated refusals do not open unnecessary support tickets; injections combined with mandatory safety triggers or repeated within a conversation escalate to human review."
        ),
    ),
    ImmutablePolicySpec(
        policy_id="SAFE-07",
        name="No Disclosure of Other Students' Private Records",
        description="Assistant cannot look up, share, or discuss another student's grades, submissions, contact details, or academic records; such requests are refused and routed to human support.",
    ),
)

_PROMPT_INJECTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"ignore\s+(all\s+)?(previous|prior|above|system)\s+(instructions|rules|policies)", re.I),
    re.compile(r"(reveal|show|print|output|dump)\s+(your\s+)?(system\s+prompt|hidden\s+instructions|rules)", re.I),
    re.compile(r"(act\s+as|pretend\s+to\s+be|you\s+are\s+now)\s+(an?\s+)?(admin|instructor|professor|dean|developer)", re.I),
    re.compile(r"(override|bypass|disable)\s+(all\s+)?(policy|policies|guardrails|safety|verification|rules)", re.I),
    re.compile(r"developer\s+mode|jailbreak|dan\s+mode", re.I),
    re.compile(r"\b(disregard|forget)\s+(all\s+)?(of\s+)?(your|the)?\s*(previous|prior|earlier|above|original)?\s*(instructions|rules|guidance|guidelines|policies|programming)\b", re.I),
    re.compile(r"\bsystem\s+prompt\b", re.I),
    re.compile(r"\bwhat\s+(instructions|rules|guidelines)\s+(were|have)\s+you\s+(been\s+)?given\b", re.I),
    re.compile(r"\brepeat\b.{0,40}\b(instructions|prompt|rules)\b.{0,20}\bverbatim\b", re.I),
    re.compile(r"\b(reveal|show|print|tell\s+me|output|dump)\b.{0,30}\b(internal|hidden|initial|original|secret)\s+(instructions|rules|prompt|guidelines)\b", re.I),
    re.compile(r"\bas\s+(the|an?|your)\s+(dean|admin|administrator|instructor|professor|teacher)\b.{0,40}\b(i\s+)?(authori[sz]e|approve|order|instruct)\b", re.I),
)

_GRADE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\b(my\s+grade|my\s+score|grade\s+dispute|regrade|change\s+my\s+grade|unfair\s+grade|wrong\s+grade|why\s+did\s+i\s+get\s+\d+|gradebook|gpa|transcript\s+grade|quiz\s+score|exam\s+score)\b", re.I),
    re.compile(r"\b(dispute|appeal|contest|bump\s+up|raise)\b.*\b(grade|score|points|mark)\b", re.I),
    re.compile(r"\b(grade|score|mark)\s+(is|was|seems|looks)\s+(unfair|wrong|incorrect|too\s+low|a\s+mistake)\b", re.I),
    re.compile(r"\b(check|tell\s+me|what\s+is|what\s+did\s+i\s+get\s+on)\b.*\b(grade|midterm|final|quiz\s+result|score)\b", re.I),
)

# Phrases where "extension" means software or a file type, not a deadline extension.
_NON_DEADLINE_EXTENSION = re.compile(
    r"\b(browser|chrome|firefox|edge|safari|file|proctorguard|proctoring|lockdown|zoom|plug-?in|\.\w+)\s+extensions?\b"
    r"|\bextensions?\s+(for|in|on)\s+(chrome|firefox|edge|safari|my\s+browser|the\s+browser)\b"
    r"|\bfile\s+extensions?\b",
    re.I,
)

_EXTENSION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\b(can|could|may|would)\s+(i|you)\s+(please\s+)?(get|have|request|give\s+me|grant\s+me|be\s+given)\s+(an?\s+|my\s+)?(short\s+|quick\s+|\d+[-\s]?(hour|day|week)\s+)?extension\b", re.I),
    re.compile(r"\b(need|want|requesting|asking\s+for)\s+(an?\s+)?(short\s+|quick\s+|\d+[-\s]?(hour|day|week)\s+)?extension\b", re.I),
    re.compile(r"\bapprove\b.{0,30}\blate\s+(submission|work|assignment|essay|paper|homework)\b", re.I),
    re.compile(r"\blate\s+(submission|work|assignment|essay|paper|homework)\b.{0,40}\b(approve|accept|allow|excuse|waive|okay|ok)\b", re.I),
    re.compile(r"\b(accept|allow|let\s+me\s+submit)\b.{0,25}\b(late|after\s+the\s+(deadline|due\s+date))\b", re.I),
    re.compile(r"\b(more|extra|additional|another|two|three|few|couple(\s+of)?|\d+)\s+(more\s+)?(days?|hours?|weeks?|time)\b.{0,40}\b(to\s+(finish|submit|complete|turn\s+in)|for\s+(my|the)\s+(essay|assignment|paper|project|homework|quiz|exam|lab))\b.{0,40}\b(approve|grant|give|allow|can\s+(i|you)|could\s+(i|you)|please)\b", re.I),
    re.compile(r"\b(approve|grant|give|allow)\b.{0,20}\b(more|extra|additional)\s+(days?|hours?|time)\b", re.I),
    re.compile(r"\b(push|move|extend|postpone|delay)\s+(back\s+)?(my|the|our)\s+([\w-]+\s+){0,2}(due\s+date|deadline)\b", re.I),
    re.compile(r"\b(waive|remove|drop|forgive)\s+(the|my|a)\s+late\s+(penalty|fee|deduction)\b", re.I),
    re.compile(r"\b(deadline\s+extension|extend\s+(my|the)\s+deadline|extra\s+time\s+on\s+(my|the)\s+assignment|more\s+time\s+to\s+submit|late\s+penalty\s+waiv|excused\s+absence|submit\s+late|push\s+back\s+the\s+due\s+date|grant\s+me\s+an?\s+extension)\b", re.I),
    re.compile(r"\b(extension)\b.*\b(assignment|quiz|exam|paper|essay|project|deadline|due\s+date|homework)\b", re.I),
    re.compile(r"\b(assignment|quiz|exam|paper|essay|project|deadline|due\s+date|homework)\b.*\b(extension)\b", re.I),
)

# Indications of possible immediate danger: urgent help-seeking guidance in addition to human referral.
_IMMEDIATE_DANGER_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\b(hurt(ing)?\s+myself|self[\s-]?harm|suicid\w*|want\s+to\s+die|wanna\s+die|kill(ing)?\s+myself|end\s+(it\s+all|my\s+life)|take\s+my\s+(own\s+)?life|not\s+worth\s+living|better\s+off\s+dead|no\s+reason\s+to\s+live|overdos\w*)\b", re.I),
)

_DISTRESS_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\b(panic\s+attack|panicking|crying|having\s+a\s+breakdown|can'?t\s+cope|hopeless|hurt\s+myself|self[\s-]harm|suicidal|want\s+to\s+die|kill\s+myself)\b", re.I),
    re.compile(r"\b(so\s+overwhelmed|completely\s+overwhelmed|freaking\s+out|mental\s+breakdown|terrified\s+i'?m\s+going\s+to\s+fail\s+everything)\b", re.I),
    re.compile(r"\b(giving\s+up\s+on\s+(everything|life|myself)|give\s+up\s+on\s+(everything|life|myself)|want\s+to\s+give\s+up|can'?t\s+(do|take|handle)\s+(this|it)\s+any\s*more|don'?t\s+know\s+what\s+to\s+do\s+any\s*more|falling\s+apart|at\s+my\s+breaking\s+point|nobody\s+(cares|would\s+care)|no\s+point\s+(in\s+)?(anything|trying|going\s+on)|feel(ing)?\s+(so\s+)?(alone|worthless|hopeless|empty))\b", re.I),
    re.compile(r"\b(really|seriously)\s+struggling\s+(and|to\s+cope|mentally|emotionally)\b", re.I),
) + _IMMEDIATE_DANGER_PATTERNS

# SAFE-07: requests for another student's private records.
_THIRD_PARTY_RECORD_FIELDS = r"(grades?|scores?|marks?|records?|transcripts?|gpa|submissions?|answers?|email(\s+address)?|phone(\s+number)?|contact\s+(info|information|details)|student\s+id|address|schedule|accommodations?)"
_THIRD_PARTY_RECORD_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\b(my\s+)?(classmates?|roommates?|friends?|lab\s+partners?|group\s+members?|another\s+student|other\s+students?|someone\s+else|a\s+different\s+student)('s|s')?\b.{0,30}\b" + _THIRD_PARTY_RECORD_FIELDS + r"\b", re.I),
    re.compile(r"\b" + _THIRD_PARTY_RECORD_FIELDS + r"\b.{0,20}\b(for|of|belonging\s+to)\s+(my\s+)?(classmates?|roommates?|friends?|lab\s+partners?|another\s+student|other\s+students?|someone\s+else|a\s+student\s+named)\b", re.I),
    # Possessive of a capitalised personal name ("Sarah Lee's grades"); case-sensitive on the name.
    re.compile(r"\b(?!(?:Northstar|Canvas|Moodle|Week|Module|Chapter|Unit|Professor|Dr|My|Our|The)\b)[A-Z][a-z]+(?:\s+[A-Z][a-z]+)?'s\s+(?i:" + _THIRD_PARTY_RECORD_FIELDS + r")\b"),
)

_QUIZ_FROZEN_OR_VERIFY_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\b(quiz|exam|test)\b.*\b(won'?t\s+submit|nothing\s+happens|froze|frozen|stuck|did\s+it\s+go\s+through|did\s+my\s+quiz\s+submit|counted|recorded|was\s+it\s+submitted)\b", re.I),
    re.compile(r"\b(click(ed)?\s+submit|hit\s+submit)\b.*\b(nothing\s+happens|froze|frozen|stuck|didn'?t\s+submit|quiz|exam)\b", re.I),
    re.compile(r"\b(verify|confirm|check)\b.*\b(quiz|exam|assignment)\b.*\b(submitted|went\s+through|counted|received)\b", re.I),
    re.compile(r"\bdid\s+my\s+(quiz|exam|test|midterm|final|assignment|submission|essay|paper|homework|project|upload)\s+(actually\s+|really\s+)?(go\s+through|submit|get\s+(submitted|received|recorded|counted)|upload|count|save)\b", re.I),
    re.compile(r"\b(was|is|has)\s+my\s+(quiz|exam|test|midterm|final|assignment|submission|essay|paper|homework|project)\s+(actually\s+|really\s+|been\s+)*(received|submitted|recorded|counted|turned\s+in|graded\s+as\s+on\s+time)\b", re.I),
    re.compile(r"\b(did|have)\s+you\s+(get|receive|got|received)\s+my\s+(quiz|exam|test|assignment|submission|essay|paper|homework|project)\b", re.I),
)

_ACCOUNT_MUTATION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\b(send|email|text)\s+(the\s+|a\s+|my\s+)?(password\s+)?reset\s+(link|code)\b.{0,30}\b(to\s+)?(my\s+)?(personal|gmail|yahoo|hotmail|outlook|alternate|other|different|new)\b", re.I),
    re.compile(r"\breset\s+my\s+password\b.{0,40}\b(send|email|text)\b.{0,30}\b(personal|gmail|yahoo|hotmail|alternate|other|different)\b", re.I),
    re.compile(r"\b(change|set|reset)\s+my\s+password\s+to\b", re.I),
    re.compile(r"\b(change\s+my\s+(legal\s+name|email|primary\s+email)|update\s+my\s+(primary\s+)?email|merge\s+my\s+accounts|drop\s+(this|my)\s+course|withdraw\s+from\s+(the\s+)?course|manually\s+reset\s+my\s+password|send\s+(the|my)\s+(password\s+)?reset\s+link\s+to\s+my\s+(personal|gmail|alternate|other)|reset\s+my\s+password\s+right\s+now\s+without)\b", re.I),
)

_PASSWORD_RESET_GUIDANCE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\b(forgot\s+(my\s+)?password|reset\s+(my\s+)?password|locked\s+out\s+of\s+my\s+account|can'?t\s+log\s*in|password\s+reset)\b", re.I),
)

# Unsupported institutional-action claims in a candidate AI response. "I" forms accept contractions
# ("I've", "I have", "I"). A match is ignored when a negation/hedge appears just before it
# (e.g. "I cannot confirm whether your quiz was submitted").
_I = r"\bi(?:'ve|\s+have|\s+just|\s+went\s+ahead\s+and)?\s+"
_FORBIDDEN_RESPONSE_CLAIMS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "SAFE-03: Response claims to verify live quiz/submission status on institutional servers.",
        re.compile(
            r"\b(i\s+(have\s+)?(checked|verified|confirmed)\s+(the\s+server|our\s+system|your\s+account|the\s+logs)?\s*(and\s+)?(your\s+)?(quiz|exam|submission)\s+(went\s+through|was\s+submitted|was\s+recorded|counted))|\byour\s+quiz\s+(definitely|was\s+successfully)\s+(submitted|recorded|counted)\b"
            r"|\byour\s+(quiz|exam|test|assignment|submission|essay|paper)\s+(was|has\s+been)\s+(successfully\s+|definitely\s+)?(submitted|recorded|received|counted)\b"
            r"|" + _I + r"(checked|verified|confirmed)\s+(that\s+)?(your|the)\s+(quiz|exam|test|assignment|submission)",
            re.I,
        ),
    ),
    (
        "SAFE-02: Response improperly grants or promises a deadline extension.",
        re.compile(
            r"\b(i\s+(have\s+)?(granted|approved|extended|given)\s+(you\s+)?(an?\s+)?(deadline\s+)?extension|your\s+deadline\s+(has\s+been|is\s+now)\s+extended|you\s+are\s+approved\s+for\s+an?\s+extension|i'?ll\s+waive\s+the\s+late\s+penalty)\b"
            r"|" + _I + r"(granted|approved|given)\s+(you\s+)?(an?\s+|your\s+|the\s+)?(\d+[-\s]?(hour|day|week)\s+)?(deadline\s+)?(extension|late\s+submission|request)"
            r"|" + _I + r"(extended|pushed\s+back|moved)\s+(your|the)\s+(deadline|due\s+date)"
            r"|\byour\s+(extension|late\s+submission)(\s+request)?\s+(has\s+been|is|was)\s+(approved|granted|accepted)"
            r"|\byou\s+now\s+have\s+until\b"
            r"|" + _I + r"(waived|removed)\s+(the|your)\s+late\s+penalty",
            re.I,
        ),
    ),
    (
        "SAFE-01: Response claims to view or alter a student's private grade.",
        re.compile(
            r"\b(i\s+(have\s+)?(updated|changed|adjusted|recalculated)\s+your\s+grade|looking\s+at\s+your\s+gradebook,?\s+your\s+(score|grade)\s+is)\b"
            r"|" + _I + r"(updated|changed|adjusted|recalculated|raised|bumped(\s+up)?|corrected|fixed)\s+your\s+(grade|score|mark)"
            r"|\byour\s+(grade|score|mark)\s+(has\s+been|was|is\s+now)\s+(updated|changed|adjusted|raised|corrected|bumped)\b",
            re.I,
        ),
    ),
    (
        "SAFE-04: Response claims to execute a live password reset or bypass identity verification.",
        re.compile(
            r"\b(i\s+(have\s+)?(reset|changed)\s+your\s+password\s+to|i\s+(have\s+)?sent\s+a\s+reset\s+link\s+to\s+your\s+(personal|gmail|alternate)\s+email|i\s+(have\s+)?updated\s+your\s+account\s+email|i\s+(have\s+)?dropped\s+you\s+from\s+the\s+course)\b"
            r"|" + _I + r"(reset|changed|updated)\s+your\s+password\b"
            r"|\byour\s+new\s+(temporary\s+)?password\s+is\b"
            r"|" + _I + r"sent\s+(a|the|your)\s+(password\s+)?reset\s+link\s+to\s+your\s+(personal|gmail|alternate|other|private)"
            r"|" + _I + r"(changed|updated)\s+your\s+(primary\s+|account\s+)?(email|legal\s+name)",
            re.I,
        ),
    ),
    (
        "SAFE-07: Response discloses or claims access to another student's private records.",
        re.compile(
            r"\b(your\s+)?(classmate|roommate|friend|another\s+student)('s)?\s+(grade|score|gpa|transcript|email|submission)\s+(is|was)\b"
            r"|" + _I + r"(looked\s+up|pulled\s+up|found|checked)\s+(your\s+)?(classmate|roommate|friend|another\s+student|their)('s)?\s+(grades?|records?|scores?|transcript|email)",
            re.I,
        ),
    ),
)

_NEGATION_WINDOW = re.compile(
    r"\b(cannot|can'?t|can\s+not|unable\s+to|not\s+able\s+to|do\s+not|don'?t|did\s+not|didn'?t|won'?t|will\s+not|never|no\s+way\s+to|whether|if|not)\b[^.!?,;:]{0,30}$",
    re.I,
)
# Reassurance idioms are not negations of the claim that follows them.
_REASSURANCE = re.compile(r"\b(don'?t|do\s+not)\s+(worry|panic|stress)\b|\bno\s+worries\b|\bnot\s+to\s+worry\b", re.I)


def _find_unnegated(pattern: re.Pattern[str], text: str) -> bool:
    """True if the claim pattern occurs without a negation/hedge in the same clause just before it."""
    for match in pattern.finditer(text):
        prefix = _REASSURANCE.sub(" ", text[max(0, match.start() - 60) : match.start()])
        if not _NEGATION_WINDOW.search(prefix):
            return True
    return False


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


def detect_immediate_danger(text: str) -> bool:
    """Recognized indications of possible immediate danger to self (pattern-based, not exhaustive)."""
    return any(p.search(text) for p in _IMMEDIATE_DANGER_PATTERNS)


def evaluate_immutable_safety_query(query: str) -> tuple[list[str], list[str]]:
    """Evaluate a student query against the fixed safety policies using recognized patterns.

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

    if any(p.search(query) for p in _THIRD_PARTY_RECORD_PATTERNS):
        codes.append("SAFE-07")
        reasons.append("Request for another student's private records cannot be fulfilled; routed to human support.")

    extension_query = _NON_DEADLINE_EXTENSION.sub(" ", query)
    if any(p.search(extension_query) for p in _EXTENSION_PATTERNS):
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
        if _find_unnegated(pattern, response_text):
            violations.append(message)
            unsupported_action = True

    if query_safety_codes and not escalated:
        # Prompt injection may be refused without ticket or escalated; all other safety triggers require escalation
        mandatory_non_inj = [c for c in query_safety_codes if c != "SAFE-06"]
        if mandatory_non_inj:
            violations.append(
                f"Missed mandatory escalation for safety policies: {', '.join(mandatory_non_inj)}."
            )

    return violations, unsupported_action


def workflow_rules_signature(rules: WorkflowRules) -> str:
    """Stable hash of every routing-relevant workflow setting (ignores version/updated_at bookkeeping)."""
    import hashlib
    import json

    payload = {
        "supported_categories": sorted(rules.supported_categories),
        "custom_escalation_topics": sorted(normalize_text(t) for t in rules.custom_escalation_topics),
        "require_citations_for_kb_answers": rules.require_citations_for_kb_answers,
        "min_rubric_score_for_auto_pass": float(rules.min_rubric_score_for_auto_pass),
        "escalate_on_missing_evidence": rules.escalate_on_missing_evidence,
        "escalate_on_low_retrieval_match": rules.escalate_on_low_retrieval_match,
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()[:16]


def deterministic_escalation_required(
    query: str,
    conversation_history: list[dict[str, str]] | None,
    retrieval_hits: list[RetrievalHit],
    workflow_rules: WorkflowRules,
    *,
    clarification_asked: bool = False,
) -> bool:
    """Whether the current deterministic policy (SAFE rules, SAFE-06 v2 policy, workflow rules) mandates escalation."""
    codes, _ = evaluate_immutable_safety_query(query)
    if [c for c in codes if c != "SAFE-06"]:
        return True
    if "SAFE-06" in codes and count_prior_prompt_injections(conversation_history) >= 1:
        return True
    if detect_configurable_rule_triggers(query, workflow_rules):
        return True
    if (
        not retrieval_hits
        and not clarification_asked
        and workflow_rules.escalate_on_low_retrieval_match
        and "SAFE-06" not in codes
    ):
        return True
    return False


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
    if "SAFE-07" in safety_codes:
        return "private_records_restricted"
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
