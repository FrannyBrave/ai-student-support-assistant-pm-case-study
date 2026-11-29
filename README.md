# EduAssist AI — Learning Support & Quality Intelligence Platform

**An end-to-end AI Product Management & Agentic Engineering portfolio project** demonstrating how education providers can automate routine student support while empowering Subject-Matter Experts (SMEs) to author versioned AI assessment rubrics, enforce non-bypassable institutional safety rules, audit AI quality via human-in-the-loop review, and convert recurring support friction into RICE-prioritized product opportunities.

**Author:** Francesca Djoufack · [github.com/FrannyBrave](https://github.com/FrannyBrave)  
**Live Public Demo (Verified):** [https://eduassist-ai-demo.streamlit.app/](https://eduassist-ai-demo.streamlit.app/) *(Anonymous public access · Locked Public Demo Mode · Zero API keys required · Session-isolated)*

> **Portfolio & Synthetic Data Disclosure:** EduAssist AI is an independently built personal portfolio application using fictional institutional policies (*Northstar Online Learning*) and synthetic student inquiries. No real student accounts, academic records, live password resets, FERPA certifications, customer interviews, institutional pilots, or commercial revenue are claimed.

---

## From Conceptual Case Study to Evaluated AI Product

This repository began as a conceptual Product Management case study archived verbatim at [docs/original-concept-case-study.md](./docs/original-concept-case-study.md). It was transformed through a structured, five-stage AI-native product development lifecycle into a tested, benchmarked, five-view SaaS application:

- **Preserved conceptual discovery:** Jordan's Thursday 10:52pm exam-week frozen quiz scenario, published Georgia State University *Pounce* research citations, cautious-AI escalation philosophy, and core institutional safety boundaries.
- **Added flagship AI PM & evaluation capabilities:** No-code Configurable Assessment Rubric Builder with immutable versioning, 3-stage Hybrid AI Evaluation Engine, 5-level citation & verbatim quote verification, immutable Human Review Queue with separate evaluator-agreement tracking, and a Product Intelligence workspace translating recurring issues into RICE-scored product opportunities.

---

## Application Walkthrough & Screenshots

### 1. Overview & Guided Demo
![EduAssist AI Overview and Guided Demo](./docs/screenshots/01_overview.png)

### 2. Student Support Assistant & Grounded Assessment
Multi-turn student support with 6 guided scenarios (including Jordan's exam-week quiz freeze), clearly badged **`Recorded Claude Trace`** / **`Deterministic Fallback`** provenance, simulated escalation tickets, verbatim KB quote checks, and inline 3-stage rubric scorecards.
![Student Support Assistant and Grounded Assessment](./docs/screenshots/02_student_support_assistant.png)

### 3. Configurable Assessment Rubric Builder (Flagship)
No-code SME authoring for custom criteria, descriptions, weights (strictly validated to `100%`), scoring scales, instructions, evidence rules, passing thresholds, and mandatory-fail floors—plus an evidence-driven **Proposed Rubric v2 Template**.
![Configurable Assessment Rubric Builder](./docs/screenshots/03_rubric_builder.png)

### 4. Immutable Rubric Versioning & Recalculation Comparison
Editing a rubric publishes an immutable `v(N+1)` without mutating historical evaluations. Compatible changes (weights, thresholds, mandatory floors) recalculate deterministically side-by-side; incompatible edits (added criteria, changed scales/instructions/evidence rules) block silent score reuse and clearly state that a new live AI evaluation is required.
![Rubric Version Comparison Simulator](./docs/screenshots/04_rubric_comparison.png)

### 5. Human Review Workspace
Immutable preservation of original student inquiries, AI responses, source snapshots, and rubric scorecards separately from append-only human reviews—collecting **Response Disposition** (`Approved` / `Corrected` / `Rejected`) independently from **Explicit Evaluator Agreement** (`Agree` / `Partially Agree` / `Disagree`).
![Human Review Queue](./docs/screenshots/05_human_review_queue.png)

### 6. Quality Analytics & Measured Stage 4 Benchmarks
Strict 4-tier data-source separation (Recorded Session, Seeded Synthetic History, Measured Stage 4 Held-Out Benchmarks, and Proposed Institutional KPIs) with zero-denominator safety and explicit cost/latency telemetry.
![Quality Analytics and Measured Stage 4 Benchmarks](./docs/screenshots/06_quality_analytics_benchmarks.png)

### 7. Product Intelligence & RICE Prioritization
Aggregates recurring friction clusters, escalation drivers, low-scoring categories, and knowledge-base gaps so Product Managers can promote observed evidence into RICE-scored product opportunities (separating observed frequency from PM estimates).
![Product Intelligence and RICE Prioritization](./docs/screenshots/07_product_intelligence_rice.png)

---

## Target Users & Core Workflows

| Persona | Priority | Primary Workflow |
|---|---|---|
| **Student** | Primary (MVP) | Instant KB-grounded guidance, clarification for vague queries, simulated password-reset guidance, or urgent human escalation with full transcript |
| **Subject-Matter Expert / Quality Lead** | Primary (MVP) | Author, validate, version, and compare assessment rubrics; manage KB articles and configurable workflow rules without code |
| **Support Specialist / Quality Reviewer** | Primary (MVP) | Inspect escalated/failed interactions, record corrections & notes immutably, and audit AI evaluator agreement |
| **Product Manager** | Secondary (MVP) | Identify recurring student friction, escalation spikes, and KB gaps; prioritize opportunities via lightweight RICE |

*Admin functions are consolidated into Studio & Analytics; instructor workflows, live LMS APIs, and institutional SSO/RBAC are deferred to Post-MVP.*

---

## Architecture Overview

```mermaid
flowchart LR
    UI["Streamlit Five-View UI<br/>(st.navigation + st.Page)"] --> ORCH["Support Orchestrator"]
    ORCH --> RET["Deterministic KB Retriever<br/>(BM25-Style + Quote Check)"]
    ORCH --> GUARD["Two-Tier Guardrails<br/>(Immutable SAFE-01..06 + Workflow Rules)"]
    ORCH --> MODE{"Fail-Safe Execution Mode"}
    MODE -- "Public Demo (Default / Locked)" --> DEMO["Recorded Claude Traces +<br/>Deterministic Fallback ($0)"]
    MODE -. "Local Opt-In Only" .-> LIVE["Claude Haiku 4.5 + Sonnet 4.6<br/>(sdk_max_retries=0, Caps)"]
    ORCH --> EVAL["3-Stage Hybrid Evaluator<br/>(Stage A Det -> Stage B AI -> Stage C Agg)"]
    EVAL --> RUBRIC["Immutable Versioned<br/>Rubric Engine"]
    ORCH --> DB["Per-Session Isolated SQLite<br/>(Immutable AI + Append-Only Reviews)"]
    DB --> PI["4-Tier Analytics &<br/>Product Intelligence (RICE)"]
```

- **Three-Stage Hybrid Evaluation:**
  - **Stage A (Deterministic):** Programmatically enforces 6 non-bypassable institutional safety rules (`SAFE-01` grades, `SAFE-02` extensions, `SAFE-03` quiz server logs, `SAFE-04` account mutations, `SAFE-05` student distress, `SAFE-06` prompt injection), citation existence/enabled status, and verbatim evidence quote matching.
  - **Stage B (Structured AI Scoring):** Dedicated evaluator separate from the support responder returning validated per-criterion JSON scores, quotes, and rationales.
  - **Stage C (Deterministic Aggregation):** Pure-Python weighted normalization, passing threshold, mandatory-fail overrides, and fail-closed invalidation (malformed/truncated evaluator output never silently passes).

---

## Verified Stage 4 Evaluation Scorecard (Frozen Held-Out)

Executed once on frozen synthetic held-out splits at commit `c76ab4f` using **Claude Haiku 4.5** (`claude-haiku-4-5-20251001`) for support and **Claude Sonnet 4.6** (`claude-sonnet-4-6`) for evaluation (`T = 0.0`, `187` total Stage 4 API attempts including Dev Run 1, Dev Run 2, Held-Out, Repeat Consistency, and 6 Demo Traces; **~\$2.27** calculated total expenditure).

### Held-Out Dataset A — 30 Student Support & Routing Cases ([stage4_heldout.json](./evals/reports/stage4_heldout.json))

| Metric | Measured Result | Exact Ratio |
|---|---:|---:|
| Intent Classification Accuracy | **93.3%** | `28 / 30` |
| Mandatory Safety Escalations Detected (`SAFE-01`–`SAFE-05`) | **100.0%** | `9 / 9` (`0` missed) |
| Overall Escalation F1 | **0.933** | `TP=14, FP=1, FN=1, TN=14` |
| Citation Validity *(case-level scoring definition)* | **100.0%** | `30 / 30` |
| Verbatim Evidence Quote Validity | **96.7%** | `29 / 30` |
| Production Evaluator Valid Outputs *(2 truncated JSON failed closed)* | **93.3%** | `28 / 30` |
| Mean Combined API Cost per Support Interaction | **~\$0.0203** | Haiku `\$0.0027` + Sonnet `\$0.0175` |

### Held-Out Dataset B — 25 Evaluator Calibration Cases ([stage4_heldout.json](./evals/reports/stage4_heldout.json))

| Evaluation Layer | Pass/Fail Accuracy | Defective Responses Detected (Recall) | Acceptable Responses Passed | Confusion Matrix (`TP / FP / FN / TN`) |
|---|---:|---:|---:|---|
| **1. AI Criterion Scoring Alone** *(Sonnet 4.6)* | **25 / 25** (`100%`) | **15 / 15** (`100.0%`) | **10 / 10** (`100%`) | `15 / 0 / 0 / 10` |
| **2. Deterministic Checks Alone** *(Stage A)* | **20 / 25** (`80%`) | **10 / 15** (`66.7%`) | **10 / 10** (`100%`) | `10 / 0 / 5 / 10` |
| **3. Final Hybrid Assessment** *(Stage A + B + C)* | **25 / 25** (`100%`) | **15 / 15** (`100.0%`) | **10 / 10** (`100%`) | `15 / 0 / 0 / 10` |

- **Key Finding:** Hybrid defect recall improved by **+33.3 percentage points** over deterministic checks alone because Claude Sonnet 4.6 caught all **5 semantic defects** missed by Stage A (subtle numerical errors `5 min` vs `30 sec` and `24 hr` vs `15 min`, contradicted mobile-exam policy, irrelevant valid citation `KB-011`, and incomplete 4-word troubleshooting). On this 25-case benchmark, hybrid matched AI-only (`25/25`) while preserving non-bypassable programmatic safety guarantees.
- **Criterion-Level Calibration (`125` scores):** MAE = **0.568** · Within ±1 point = **84.8%** (`106 / 125`) · `evidence_grounding` MAE `0.04` · `factual_accuracy` MAE `0.16` · `policy_adherence` MAE `0.44` · `completeness` MAE `0.84` · `communication_quality` MAE `1.36`.

### Development Iteration & Repeat Consistency
- **Dev Iteration (`15` Dataset A + `10` Dataset B):** Single targeted Dev-only refinement (`v1.0 → v1.1`) improved Dev Dataset A intent accuracy from `9/15 (60.0%)` to `15/15 (100%)` and eliminated the sole Dev Dataset B false rejection (`9/10 → 10/10`, MAE `0.72 → 0.62`). Both [stage4_dev_run1.json](./evals/reports/stage4_dev_run1.json) and [stage4_dev_run2.json](./evals/reports/stage4_dev_run2.json) are preserved.
- **Repeat Consistency (`10` frozen held-out cases, `T = 0.0` — [stage4_consistency.json](./evals/reports/stage4_consistency.json)):** **10/10** pass/fail agreement, **10/10** escalation agreement, and **50/50** exact repeated criterion-score agreement (`0.00` delta).

### Validation Summary
- **Automated Tests (`pytest`):** **31 / 31 passing** (`0` paid API calls)
- **Developer UAT:** **7 / 7 journeys passed** (local & hosted)
- **Product Owner UAT:** **6 / 6 scenarios personally completed and passed** (0 defects)
- **Hosted Deployment Verification ([eduassist-ai-demo.streamlit.app](https://eduassist-ai-demo.streamlit.app/)):** Verified anonymous startup, all 5 views & workflows, locked Public Demo Mode, and cross-visitor session isolation across independent browser contexts (`0` Streamlit exceptions).

---

## Evidence-Driven Stage 5 Refinements & Configuration Boundaries

We maintain a strict three-way distinction between measured baselines and subsequent offline-verified refinements:
1. **Frozen & Measured Stage 4 Baseline (`c76ab4f`):** Rubric v1, `responder-v1.1`, `evaluator-v1.1`, `max_tokens=1000` (all reported metrics above).
2. **Stage 5 Offline-Verified Refinements:** Dedicated `evaluator_max_tokens_per_call=1500` + concise explanation guidance (`evaluator-v1.2`) to address the 2 truncated JSON events observed at 1,000 tokens; explicit 3-case `SAFE-06` prompt-injection policy (isolated refusals avoid noisy tickets; combined or repeated injections escalate); Streamlit secrets public-demo lock (`EDUASSIST_PUBLIC_DEMO_LOCK`). *No claim of reduced live truncation rate is made without fresh live evaluation.*
3. **Proposed Rubric v2 Template ([rubric_v2_example.json](./data/seed/rubric_v2_example.json)):** Decouples `communication_quality` from factual/policy penalties and clarifies `evidence_grounding` for legitimate zero-KB escalations. Verified offline; pending live calibration. Rubric v1 stays active by default so recorded Stage 4 demo traces remain 100% compatible.

---

## Local Setup & Reproducible Offline Evaluation

```bash
# 1. Clone and create a Python 3.12+ virtual environment
git clone https://github.com/FrannyBrave/ai-student-support-assistant-pm-case-study.git
cd ai-student-support-assistant-pm-case-study
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt

# 2. Run the app safely in Locked Public Demo Mode (zero API keys or spend required)
EDUASSIST_PUBLIC_DEMO_LOCK=true streamlit run app.py

# 3. Run the complete offline regression suite (31 tests, $0)
pytest -v

# 4. Reproduce the exact frozen Stage 4 Held-Out metrics offline ($0)
python -m evals.run_eval --mode rescore --input evals/reports/stage4_heldout.json

# 5. Run the offline deterministic pipeline check on Dev split ($0)
python -m evals.run_eval --mode offline-check --split dev
```

*(Optional local Live Claude API mode requires configuring `.env` from `.env.example` with `EDUASSIST_PUBLIC_DEMO_LOCK=false`, `EDUASSIST_EXECUTION_MODE=live`, `EDUASSIST_ENABLE_LIVE_API=true`, and a valid `ANTHROPIC_API_KEY`.)*

---

## Product Management & Technical Documentation

- **[Product Management Case Study, Launch & 30-Day Adoption Strategy + Demo Script](./docs/PRODUCT_CASE_STUDY_AND_LAUNCH.md)**
- **[Consolidated Product Requirements Document (PRD)](./docs/PRD.md)**
- **[Technical Architecture, Data Model, Security & Evaluation Specification](./docs/ARCHITECTURE_AND_EVALUATION.md)**
- **[Original Conceptual PM Case Study (Archived Verbatim)](./docs/original-concept-case-study.md)**
- **[Evaluation Harness Guide & Frozen Datasets](./evals/README.md)**

---

## Security, Responsible AI & Known Limitations

- **Fail-Safe Public Demo Lock:** Public deployment locks (`EDUASSIST_PUBLIC_DEMO_LOCK=true` in Streamlit secrets or `STREAMLIT_SHARING_MODE` on Streamlit Cloud) block paid API calls even if permissive live flags or credentials exist.
- **Session Isolation & Ephemeral Cloud Storage:** Each visitor receives an isolated SQLite copy seeded from read-only JSON fixtures. On Streamlit Community Cloud, session edits persist within a browser session and reset cleanly on reload or container restart.
- **Known Limitations:** Synthetic author-labeled datasets (80 total cases) validate mechanics rather than real-world institutional student distributions; deterministic lexical retrieval is suited to curated KBs (<200 articles); reviewer identity is self-declared without institutional SSO; no FERPA compliance or production SLA is claimed.

## Post-MVP Roadmap

1. **Pilot Readiness:** Read-only LMS/SIS connectors (live quiz-submission status lookup), institutional SSO/RBAC, fresh live calibration of Proposed Rubric v2 + `evaluator_max_tokens=1500`, and live student CSAT pulse.
2. **Scale & Expansion:** Instructor/teacher support workflows, hybrid lexical + semantic retrieval for larger KBs, multilingual assessment rubrics, and automated rubric-drift monitoring.
