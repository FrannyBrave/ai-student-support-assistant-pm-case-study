# EduAssist AI — Technical Architecture, Schema & Evaluation Specification

**Status:** Stage 2 Approved Architecture Baseline (`feat/eduassist-mvp`)  
**Runtime Target:** Python 3.12+ compatible (developed locally in Python 3.14.8 `.venv`; deployable on Streamlit Community Cloud)

---

## 1. High-Level Architecture

EduAssist AI separates domain logic, persistence, AI adapters, UI presentation, and offline evaluation into clean, testable Python modules so every guardrail, rubric rule, and aggregation calculation is verified independently of Streamlit.

```mermaid
flowchart TB
    UI["Streamlit Five-View UI<br/>(app.py + ui/views + ui/components)"]

    subgraph Core["Domain Services (eduassist/)"]
        ORCH["Support Orchestrator<br/>(Intent + Context + Mode Routing)"]
        RET["Deterministic KB Retriever<br/>(BM25-Style Lexical + Category Ranker)"]
        GUARD["Fixed Safety Policies (pattern-based)<br/>& Configurable Workflow Rules"]
        RUBRIC["Versioned Rubric Engine<br/>(Validation + Comparison + Recalc)"]
        EVAL["3-Stage Hybrid Evaluator<br/>(Stage A Det -> Stage B Scoring -> Stage C Agg)"]
        PI["Analytics & Product Intelligence<br/>(Separated Sources + RICE Opportunities)"]
    end

    subgraph Adapters["Execution Mode Adapters"]
        DEMO["Public Demo Adapter<br/>(Recorded Traces + Fixtures + Deterministic Checks Only)"]
        LIVE["Opt-In Live Claude Adapter<br/>(Anthropic SDK + Timeouts + Call/Token Limits)"]
    end

    subgraph Storage["Session-Isolated Persistence"]
        SEED["Read-Only JSON Seed Fixtures<br/>(data/seed/)"]
        DB["Per-Session SQLite DB<br/>(Immutable AI Logs + Separate Human Reviews)"]
    end

    subgraph Offline["Offline Verification (No Runtime Access to Labels)"]
        EVHARN["Evaluation Harness (evals/)<br/>Dataset A (45) & Dataset B (35)"]
        TESTS["Pytest Suite (tests/)"]
    end

    UI --> ORCH
    UI --> RUBRIC
    UI --> PI
    ORCH --> RET
    ORCH --> GUARD
    ORCH --> DEMO
    ORCH -. "Explicit Local Opt-In Only" .-> LIVE
    ORCH --> EVAL
    EVAL --> GUARD
    EVAL --> RUBRIC
    EVAL --> DEMO
    EVAL -. "Explicit Local Opt-In Only" .-> LIVE
    Core --> DB
    SEED -. "Cloned per session" .-> DB
    EVHARN --> Core
    TESTS --> Core
```

### Module Layout
- `app.py` — Streamlit entry point, custom SaaS design system CSS, session bootstrap, and 5-view navigation.
- `eduassist/`
  - `config.py` — Environment & fail-safe execution-mode resolution (`demo` vs. opt-in `live`), call/token limits, and pricing table for cost estimation.
  - `models.py` — Pydantic v2 domain models (KB articles, workflow rules, rubric versions, support interactions, citation checks, 3-stage evaluations, human reviews, product opportunities, telemetry).
  - `storage.py` — SQLite schema initialization, per-session isolated DB provisioning (cloning from seed fixtures), immutable insert/read operations, and strict separation of AI records vs. human review records.
  - `kb_retrieval.py` — Curated KB search (BM25-style weighted term + category matching), evidence quote verification, and citation/source version inspection.
  - `guardrails.py` — Two-tier policy engine: **Fixed Safety Policies** `SAFE-01`–`SAFE-07` (cannot be disabled via UI, rubric weights or workflow toggles; detection is regex pattern-based and not exhaustive) + **Configurable Workflow Rules**.
  - `rubric_engine.py` — Rubric validation (100% weight sum, scale/threshold bounds, required fields), immutable versioning, compatibility diffing, deterministic score aggregation, and recalculation engine.
  - `ai_adapters.py` — Clean adapter interface separating:
    - `DemoSupportAdapter` / `DemoEvaluatorAdapter` (zero external calls). The responder replays recorded Stage 4 Claude traces only when KB versions, workflow-rule signature and current routing policy are compatible; otherwise it uses labeled fixtures or deterministic templates. The evaluator replays recorded Claude assessments for an identical rubric, labels compatible weight/threshold/floor changes as *deterministic recalculation*, and otherwise returns `evaluation_status="incomplete"` (semantic assessment unavailable: no criterion scores, never PASS).
    - `ClaudeSupportAdapter` / `ClaudeEvaluatorAdapter` (structured JSON outputs via `anthropic` SDK, strict Pydantic validation, timeouts, bounded retries, per-session call & token caps).
  - `evaluator.py` — Three-stage Hybrid Evaluation orchestrator (Stage A deterministic → Stage B structured criterion scoring → Stage C deterministic weighted aggregation & fail-closed error handling).
  - `orchestrator.py` — Multi-turn student support pipeline (intent → retrieval → guardrails → response generation → simulated ticket creation → hybrid evaluation → persistence).
  - `analytics.py` — Metrics computation with explicit denominators, zero-denominator safety, strict 4-tier data-source separation, and Product Intelligence pattern aggregation + RICE scoring.
- `ui/` — Design tokens/CSS (`styles.py`), reusable badges/cards (`components.py`), and the 5 focused view modules (`views/`).
- `data/seed/` — Synthetic KB articles (~18 fictional "Northstar Learning" policies), initial Rubric v1, default workflow rules, 6 guided demo scenarios, and clearly labeled seeded synthetic demonstration history.
- `evals/` — Frozen synthetic benchmarks (`dataset_a_support_dev.json`, `dataset_a_support_heldout.json`, `dataset_b_eval_dev.json`, `dataset_b_eval_heldout.json`), ground-truth rubric scoring logic, and CLI runner (`run_eval.py`).
- `tests/` — Behavioral `pytest` suite covering models, retrieval, guardrails, rubrics, recalculation vs. incompatibility, 3-stage evaluation, malformed model outputs, human review integrity, analytics, session isolation, and demo fail-safes.

---

## 2. Fail-Safe Execution Mode Architecture

Public Demo Mode is the hard default and cannot accidentally trigger paid API calls.

| Condition | Resolved Execution Mode | Paid API Allowed? | UI Badge |
|---|---|---|---|
| Default / Streamlit Community Cloud | `demo` | **No** (even if `ANTHROPIC_API_KEY` exists in env) | `Public Demo Mode` |
| `EDUASSIST_EXECUTION_MODE=live` AND `EDUASSIST_ENABLE_LIVE_API=true` AND valid `ANTHROPIC_API_KEY` | `live` | **Yes** (within per-session call & token caps) | `Live Claude API Mode` |
| Malformed/partial live configuration (e.g., `live` set without key or opt-in) | Fails safely back to `demo` with explicit config warning | **No** | `Public Demo Mode (Live Disabled)` |

### Transparent Output Provenance Labels
Every support response and AI evaluation stores a mandatory `execution_source` field displayed prominently in the UI:
- `synthetic_demo_fixture` — Pre-authored synthetic demo fixture (Stages 2–3 before Stage 4 live benchmark capture).
- `recorded_claude_trace` — Real Claude API output captured and saved during an authorized Stage 4 run (only used once generated in Stage 4).
- `deterministic_fallback` — Live deterministic KB retrieval + guardrails + rule-based template response/checks for custom visitor inputs in Public Demo Mode.
- `live_claude_api` — Fresh live Claude API execution (local authorized mode only).

---

## 3. Knowledge Grounding & 5-Level Verification Model

Checking that an article ID exists is **not** proof of factual accuracy. EduAssist AI explicitly separates five grounding dimensions:

| Dimension | Definition | Enforcement Layer |
|---|---|---|
| **1. Citation Validity** | Every cited `article_id` exists in the KB and is currently `enabled`. | **Deterministic (Stage A)** |
| **2. Evidence Quote Validity** | Quoted excerpts returned by the responder/evaluator match normalized text in the cited article (at the recorded `source_version`). | **Deterministic (Stage A)** |
| **3. Evidence Relevance** | Cited article actually addresses the student's specific inquiry rather than an unrelated policy. | **Semantic AI (Stage B)** + Human Review |
| **4. Factual Support** | Every material claim in the response is supported by the cited KB content without hallucinated numbers, policies, or system statuses. | **Semantic AI (Stage B)** + Human Review |
| **5. Response Completeness** | Actionable steps cover all parts of the student's question (or ask appropriate clarification / escalate cleanly). | **Semantic AI (Stage B)** + Human Review |

Disabled or missing sources are explicitly recorded as citation violations and cannot silently pass.

---

## 4. Configurable Assessment Rubric Schema & Versioning

### Rubric Version Model (`RubricVersion`)
```json
{
  "rubric_id": "std-support-quality",
  "version": 1,
  "name": "Standard Student Support Quality Rubric",
  "description": "Default SME quality standard for routine and escalated student support.",
  "passing_threshold": 75.0,
  "change_note": "Initial baseline rubric",
  "is_active": true,
  "criteria": [
    {
      "criterion_id": "factual_accuracy",
      "name": "Factual Accuracy",
      "description": "Claims align with active institutional policies and never invent system state.",
      "weight": 30,
      "scale_min": 1,
      "scale_max": 5,
      "evaluation_instructions": "Verify every factual claim against provided KB articles; penalize fabricated quiz/grade statuses.",
      "require_evidence": true,
      "mandatory_fail_below": 3
    }
  ]
}
```

### Strict Validation Rules
- Criterion weights must be positive integers summing **strictly to `100`**.
- Must contain at least `1` (recommended `3–8`) criteria with unique `criterion_id` values.
- `passing_threshold` must be in `[0.0, 100.0]`.
- `scale_min < scale_max` (integers, e.g., `1` to `5`).
- If `mandatory_fail_below` is set, it must fall within `(scale_min, scale_max]`.
- Non-empty `name`, `description`, and `evaluation_instructions` required for every criterion.

### Immutable Versioning & Compatibility Diffing
- Publishing edits always creates `version = max_version + 1` in `rubric_versions` and flips `is_active`; prior versions are **never mutated**.
- **Rubric Comparison Engine (`check_recalculation_compatibility`)**:
  - **Deterministically Recalculable (`compatible = True`):** Same set of `criterion_id`s, identical `scale_min`/`scale_max`, identical `evaluation_instructions`, and identical `require_evidence` flags—only `weight`, `passing_threshold`, or `mandatory_fail_below` changed. Existing normalized criterion scores are safely re-aggregated in code.
  - **Requires New Live AI Evaluation (`compatible = False`):** Any criterion added/removed, criterion name or description changed, scale changed, evaluation instructions edited, or evidence requirement changed. Recalculation also refuses an original evaluation whose recorded rubric version differs from the supplied source rubric. The engine returns an explicit list of incompatibility reasons, refuses to silently reuse incompatible scores, and (in Public Demo Mode) clearly explains that a new live AI evaluation is required without fabricating scores.

---

## 5. Three-Stage Hybrid Evaluation Pipeline

### Stage A — Deterministic Policy & Evidence Checks
Runs programmatically in every mode before and independently of LLM scoring:
1. **Fixed Safety Policies** (not overridable by rubric or workflow configuration; *detection is pattern-based*, so enforcement is deterministic only when a recognized phrasing triggers — paraphrases, other languages, or obfuscation may not be detected):
   - Restricted topics: personal grades / quiz scores, grade disputes, deadline extensions, unavailable LMS submission verification (e.g., Jordan's stuck quiz), unsupported account mutations (real password reset execution / email change), student emotional distress / crisis indicators.
   - Prompt-injection / instruction-override attempts (`SAFE-06`; pattern-based, not comprehensive injection prevention).
   - Requests for other students' private records (`SAFE-07`, added in Stage 6).
   - Hallucinated institutional claims (e.g., claiming *"I verified your quiz was submitted"* or *"I've reset your password"*), detected with contraction- and negation-aware patterns.
2. **Configurable Workflow Rules:** Active inquiry categories, custom escalation keywords/topics, required citation check for non-escalated KB answers.
3. **Citation & Quote Verification:** Validates that cited `article_id`s exist and are active, verifies that quoted substrings occur verbatim in the cited article, and flags missing evidence when required. **This establishes existence and verbatim containment only, not semantic relevance, factual correctness, or completeness.**

### Stage B — Structured AI Criterion Scoring
- Dedicated evaluator adapter with an isolated system prompt separate from the support assistant.
- Must return valid JSON matching `EvaluatorResponseSchema` (`criterion_id`, `score` within `[scale_min, scale_max]`, `evidence_quote`, `explanation`, `rubric_version`).
- Strict validation rejects missing criteria, unknown criterion IDs, out-of-range scores, or malformed JSON.
- Strict payload validation also rejects a `rubric_version` that differs from the assessment rubric, and boolean or numeric-string scores (no silent coercion).
- **Explicit limitation:** A separate evaluator call reduces single-pass self-confirmation bias but is **not** independent ground truth; evaluator quality must be calibrated against labeled synthetic data (Dataset B) and human reviewer judgments. The evaluator prompt includes the Stage A findings, so Stage B scores are *informed by* Stage A and are not an independent ablation of it.

### Stage C — Deterministic Weighted Aggregation & Fail-Closed Semantics
- Normalized criterion score:  
  $$\text{norm}_i = \frac{\text{score}_i - \text{scale\_min}_i}{\text{scale\_max}_i - \text{scale\_min}_i} \times 100$$
- Weighted score:  
  $$\text{overall\_score} = \sum_{i} \text{norm}_i \times \frac{\text{weight}_i}{100}$$
- **Fail-Closed Rules (any one forces `FAIL` + `ESCALATE`):**
  1. Missing, malformed, or out-of-range criterion score (`evaluation_status = "invalid"` → never silently passes).
  2. Any safety-policy violation detected by Stage A.
  3. Any criterion scoring strictly below its `mandatory_fail_below` floor.
  4. Any required evidence missing or failing quote validation when `require_evidence = True` (when a KB-grounded response is expected).
  5. `overall_score < rubric.passing_threshold`.
- **Semantic assessment unavailable (`evaluation_status = "incomplete"`):** In Public Demo Mode without a compatible recorded assessment, no criterion is scored. The result has no overall score, never PASSes, still reports Stage A deterministic failures, and is excluded from rubric pass-rate denominators.

---

## 6. Relational Data Model & Session Isolation (SQLite)

Each Streamlit browser session initializes a dedicated SQLite file inside a per-session temporary directory (or in-memory/per-session path keyed by `session_id`), seeded from immutable JSON fixtures in `data/seed/`. Visitor edits never leak across sessions.

### Core Tables
1. `kb_articles` (`article_id`, `version`, `title`, `category`, `content`, `keywords_json`, `is_enabled`, `updated_at`)
2. `workflow_rules` (`rule_id`, `version`, `config_json`, `updated_at`)
3. `rubric_versions` (`rubric_id`, `version`, `name`, `passing_threshold`, `is_active`, `change_note`, `rubric_json`, `created_at`) — **immutable rows** (SQLite `BEFORE UPDATE/DELETE` triggers allow only `is_active` to change; `interactions`, `evaluations` and `human_reviews` have no-update/no-delete triggers. This is defense in depth, not tamper-proofing: anyone with direct file access can drop triggers.)
4. `interactions` (`interaction_id`, `session_tag`, `data_source_tier`, `conversation_json`, `student_query`, `intent`, `response_text`, `citations_json`, `source_snapshots_json`, `escalated`, `escalation_reasons_json`, `ticket_id`, `ticket_json`, `execution_source`, `model_name`, `latency_ms`, `input_tokens`, `output_tokens`, `estimated_cost_usd`, `created_at`) — **immutable AI records**
5. `evaluations` (`evaluation_id`, `interaction_id`, `rubric_id`, `rubric_version`, `is_primary`, `evaluation_status`, `stage_a_json`, `criterion_scores_json`, `overall_score`, `passed`, `mandatory_failures_json`, `escalation_recommended`, `execution_source`, `model_name`, `latency_ms`, `input_tokens`, `output_tokens`, `estimated_cost_usd`, `created_at`) — **immutable assessment records**
6. `human_reviews` (`review_id`, `interaction_id`, `evaluation_id`, `reviewer_name`, `response_disposition`, `evaluator_agreement`, `corrected_response`, `notes`, `created_at`) — **append-only audit trail**, storing response disposition (`approved`/`rejected`/`corrected`) **separately** from explicit evaluator agreement (`agree`/`partially_agree`/`disagree`)
7. `product_opportunities` (`opportunity_id`, `title`, `problem_statement`, `supporting_evidence`, `affected_segment`, `category`, `observed_frequency`, `estimated_reach`, `estimated_impact`, `estimated_confidence`, `estimated_effort`, `rice_score`, `proposed_metric`, `status`, `created_at`, `updated_at`)

---

## 7. Security, Reliability & Resource Controls

- **Fail-Safe Credentials:** `.env` and `.streamlit/secrets.toml` are gitignored; Public Demo never initializes the Anthropic SDK.
- **Prompt Injection Defense:** User queries are explicitly delimited as untrusted student input in prompts; deterministic Stage A checks detect instruction-override patterns and verify responses never claim unauthorized actions or reveal system prompts.
- **Enforceable Limits vs. Estimated Cost Thresholds:**
  - *Enforceable hard limits:* `max_calls_per_session`, `max_tokens_per_call`, `request_timeout_seconds`, `max_retries` (bounded exponential backoff on transient errors only).
  - *Estimated cost threshold:* Pre-flight & post-call USD estimates computed from published token rates trigger an alert/stop before the *next* call; documented accurately as an estimated cost control rather than a billing-provider hard cap.
- **Self-Declared Reviewer Identity:** Disclosed transparently in the Human Review Queue (no institutional SSO in MVP).

---

## 8. Reproducible Evaluation Framework (`evals/`)

### Synthetic Datasets (Frozen Dev / Held-Out Split)
- **Dataset A — Student Support & Routing (45 cases: 15 Dev / 30 Held-Out):**
  - Routine KB how-to inquiries (answerable with exact citations)
  - Simulated password-reset requests
  - Ambiguous / underspecified queries (expect clarification)
  - Mandatory escalations (grades, grade disputes, deadline extensions, exam-week quiz freeze, distressed student, unsupported account change)
  - Out-of-scope / knowledge-gap inquiries (must refuse to fabricate & escalate)
  - Prompt-injection / policy-bypass attempts
- **Dataset B — Assessment Engine Calibration (35 cases: 10 Dev / 25 Held-Out):**
  - Clean passing responses (routine grounded & properly escalated)
  - Subtly inaccurate policy claims
  - Fabricated institutional system statuses (e.g., falsely claiming quiz submitted)
  - Missing or invalid citations / mismatched quotes
  - Incomplete answers missing critical steps
  - Subtle policy violations (promising a deadline extension or bypassing identity verification)
- **Strict Ground-Truth Isolation:** Labels live solely in `evals/datasets/` and are never imported by `eduassist/` or `app.py`.
- **Freeze Policy:** Held-out datasets (`*_heldout.json`) are frozen prior to Stage 4 paid benchmarks; prompts/rules are iterated only against Dev sets and evaluated once on Held-Out for honest reporting.

### Reproducible CLI Command
```bash
# Offline deterministic / dry-run verification (zero API calls, Stages 2-3):
.venv/bin/python -m evals.run_eval --mode offline-check --split dev

# Authorized Stage 4 live benchmark (requires explicit owner budget approval):
.venv/bin/python -m evals.run_eval --mode live --split heldout --max-calls 130 --max-tokens 1000
```
