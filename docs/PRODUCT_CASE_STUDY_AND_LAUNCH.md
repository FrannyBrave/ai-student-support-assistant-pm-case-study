# EduAssist AI — Product Management Case Study, Launch Strategy & Demo Script

**Author:** Francesca Djoufack (Product Owner & AI-Native Builder)  
**Product:** EduAssist AI — Learning Support & Quality Intelligence Platform  
**Live Public Demo:** [https://eduassist-ai-demo.streamlit.app/](https://eduassist-ai-demo.streamlit.app/)  
**Repository:** [github.com/FrannyBrave/ai-student-support-assistant-pm-case-study](https://github.com/FrannyBrave/ai-student-support-assistant-pm-case-study)  
**Original Conceptual Baseline:** Preserved verbatim at [original-concept-case-study.md](./original-concept-case-study.md)

> **Scope & Evidence Integrity Notice:** EduAssist AI is an independently built personal portfolio application using fictional institutional policies (*Northstar Online Learning*) and synthetic student inquiries. All benchmark metrics, test results, and UAT records come directly from committed artifacts in this repository. No real student records, customer interviews, institutional deployments, ticket deflection savings, CSAT scores, or commercial revenue are fabricated or claimed.

---

## 1. Problem and Opportunity

### Student & Institutional Support Challenges
Students on online learning platforms frequently get blocked on routine issues—assignment uploads, browser/SSO errors, forgotten passwords, or frozen quizzes—right before deadlines. During start-of-semester and exam-week peaks, manual ticketing queues stretch to 2–3 business days, turning simple platform friction into missed deadlines and student stress.

At the same time, education providers face two structural barriers when adopting AI support:
1. **Unmonitored AI Quality Risk:** A generic chatbot that fabricates quiz-submission confirmations, promises unauthorized deadline extensions, or cites outdated policies creates severe institutional risk. Subject-matter experts (SMEs) need a no-code way to define, weight, version, and audit AI quality standards.
2. **Disconnected Product Insight:** Frontline student support logs reveal recurring usability failures and documentation gaps, yet those signals rarely reach product managers in a structured, prioritized form.

### Published Research vs. Unvalidated Assumptions
- **Published Research (Real Evidence):** Georgia State University's AI student assistant (*Pounce*) handled **50,000+ student messages** with **fewer than 1%** requiring staff intervention ([Campus Technology, 2017](https://campustechnology.com/articles/2017/03/07/using-ai-chatbots-to-freeze-summer-melt-in-higher-ed.aspx?p=1)) and achieved a **21.4% reduction in summer melt** in a randomized study ([Harvard Graduate School of Education, 2017](https://www.gse.harvard.edu/news/uk/17/04/smarter-tech-smooth-path-college)), routing unresolvable questions to human staff.
- **Unvalidated Customer Assumptions (Require Real Pilot Validation):**
  1. Repeat how-to and access questions constitute the majority of a target institution's ticket volume.
  2. Students prefer instant, citation-backed self-service for routine issues and fast human escalation for grade/deadline issues.
  3. Quality leads will adopt a no-code rubric editor to govern AI outputs rather than relying on engineering prompt tickets.
  4. Aggregating escalation and low-score patterns accelerates product discovery compared to manual ticket audits.

### Target Users & Jobs to Be Done (MVP)
- **Student (Primary):** *"When I'm blocked before a deadline, give me verified step-by-step help immediately—or escalate to a human with full context without guessing."*
- **Subject-Matter Expert / Quality Lead (Primary):** *"Let me encode institutional quality expectations into versioned rubrics and rules without writing code or altering historical scores."*
- **Support Specialist / Quality Reviewer (Primary):** *"Give me escalated or failed interactions alongside cited source text and criterion scores so I can resolve accurately, record corrections, and audit the AI evaluator."*
- **Product Manager (Lightweight Secondary):** *"Surface recurring student friction, escalation drivers, and knowledge-base gaps so I can prioritize concrete product improvements."*
- **Admin / Instructors:** Administrator controls are folded into Studio & Analytics; instructor workflows and multi-tenant SSO/RBAC are explicitly deferred to Post-MVP.

---

## 2. Product Strategy, Reassessed RICE & Key Tradeoffs

### Evolution from Concept Case Study to Working Product
The original conceptual case study ([original-concept-case-study.md](./original-concept-case-study.md)) scoped a 3-feature deflection chatbot (automatic password resets, how-to answers, human handoff). Transforming that concept into **EduAssist AI** required reassessing RICE prioritization around institutional trust, safe portfolio boundaries, and differentiated AI product ownership:

| Capability | Original Concept | Reassessed RICE | MVP Decision |
|---|---|---:|---|
| Deterministic Safety Guardrails & Human Escalation | Yes (8.1) | **11.4** | **Must-Have** (`SAFE-01`–`SAFE-07`) |
| Simulated Password-Reset Guidance & Ticket Flow | Reframed (was 7.2) | **11.4** | **Must-Have (Reframed for safety)** |
| Grounded How-To Support + Citation/Quote Checks | Yes (5.3) | **8.5** | **Must-Have** |
| Configurable Assessment Rubric Builder & Versioning | New (Flagship) | **7.6** | **Must-Have** |
| Hybrid 3-Stage AI Evaluation Engine | New (Flagship) | **6.8** | **Must-Have** |
| Rubric Comparison & Recalculation Simulator | New | **6.8** | **Must-Have** |
| Human Review Queue (Immutable Audit + Dual Judgment) | Expanded | **6.3** | **Must-Have** |
| Quality Analytics & Lightweight Product Intelligence | New | **5.1** | **Must-Have** |
| Live LMS Quiz-Submission Verification / Teachers / Multilingual | Yes (1.3 / 1.1 / 0.5) | **1.0 / 1.1 / 0.5** | **Deferred to Post-MVP** |

### Major Product Tradeoffs
1. **Simulated vs. Live Password Resets:** Replaced live account mutations from the original concept with clearly labeled *Simulated Password-Reset Guidance* enforcing identity-verification rules without touching real accounts or sending external emails.
2. **Cautious Escalation vs. Aggressive Deflection:** Fixed safety policies (`SAFE-01`–`SAFE-07`) always override rubric weights when their recognized patterns trigger—accepting slightly higher escalation volume rather than risking fabricated quiz confirmations or unauthorized extensions. Pattern-based detection is not exhaustive, which is why human review remains part of the design.
3. **Deterministic Lexical Retrieval vs. Vector Database:** For an 18-article curated KB, BM25-inspired deterministic retrieval is transparent, zero-infra, and debuggable; semantic hybrid retrieval is deferred until KB scale justifies it (~200+ articles).
4. **Lightweight Product Intelligence vs. Full Issue Tracker:** Captures observed operational frequency separately from PM-estimated RICE inputs without turning the workspace into a Jira clone.

---

## 3. Product Development & Agentic Build Approach

Built using an **AI-native, product-owner-led development workflow** across five structured stages—moving from repository discovery and consolidated PRD/Architecture specs ([PRD.md](./PRD.md), [ARCHITECTURE_AND_EVALUATION.md](./ARCHITECTURE_AND_EVALUATION.md)) into incremental Python/Streamlit implementation on feature branch `feat/eduassist-mvp` while preserving `main` untouched:

- **Five-View B2B SaaS Workspace:** `Overview & Guided Demo`, `Student Support Assistant`, `Rubric & Workflow Studio` (3 tabs), `Human Review Queue`, and `Quality & Product Intelligence` (2 tabs), routed via Streamlit's native `st.navigation` + `st.Page` for zero cross-view DOM leakage.
- **Flagship Configurable Assessment Framework:** Validates weights summing strictly to `100%`, publishes immutable versions (`v1`, `v2`, ...), preserves historical evaluations under their original rubric version, and strictly separates valid deterministic recalculation (weights/thresholds/mandatory floors) from incompatible edits (added criteria, changed scales/instructions/evidence rules) that require a genuinely new live AI evaluation.
- **5-Level Grounding Distinction:** Explicitly separates deterministic checks (1. Citation existence/enabled status, 2. Verbatim quote substring match) from semantic evaluation (3. Evidence relevance, 4. Factual support, 5. Response completeness).
- **Human Oversight Integrity:** Stores original AI outputs & evaluations immutably and collects **Response Disposition** separately from **Explicit Evaluator Agreement** so correcting a flawed response that the AI judge rightly flagged as `FAIL` still accurately credits evaluator agreement.

---

## 4. Experimentation & Measured Stage 4 Evaluation

All live Stage 4 evaluations were executed under a cumulative ledger ([stage4_budget_ledger.json](../evals/reports/stage4_budget_ledger.json)) totaling **187 API attempts** and **~\$2.27** calculated expenditure (`claude-haiku-4-5-20251001` responder + `claude-sonnet-4-6` evaluator, `sdk_max_retries=0`, `T=0.0`). Datasets were verified to have **0 exact** and **0 near-duplicate** overlaps between Dev and Held-Out.

### Development Iteration (Dev Split Only: Dataset A 15 + Dataset B 10)
- **Run 1 (`v1.0` — [stage4_dev_run1.json](../evals/reports/stage4_dev_run1.json)):** Surfaced three specification gaps: missing intent taxonomy definitions (`9/15` intent accuracy), over-clarification on direct KB / KB-gap queries (`1` false escalation), and evaluator unawareness of EduAssist AI's simulated escalation ticket feature (`1` false rejection on `B-DEV-02`).
- **Single Targeted Refinement (`v1.1`, frozen at commit `c76ab4f` — [stage4_dev_run2.json](../evals/reports/stage4_dev_run2.json)):** Added explicit intent definitions, clarified direct-KB vs. clarification vs. KB-gap routing, and documented simulated escalation tickets in the evaluator prompt. Dev Dataset A improved to `15/15` intent accuracy and `1.000` escalation F1; Dev Dataset B improved from `9/10` to `10/10` pass/fail accuracy (`MAE 0.72 → 0.62`).

### Frozen Held-Out Results (Executed Once at Commit `c76ab4f` — [stage4_heldout.json](../evals/reports/stage4_heldout.json))

| Benchmark | Measured Result | Notes & Exact Denominator |
|---|---|---|
| **Dataset A (30 Support Cases) — Intent Accuracy** | **93.3%** | `28 / 30` |
| **Dataset A — Mandatory Safety Escalations Detected** | **100.0%** | `9 / 9` (`0` missed) |
| **Dataset A — Overall Escalation F1** | **0.933** | `TP=14, FP=1, FN=1, TN=14` |
| **Dataset A — Responses with citations: existing & enabled articles** | **21 / 21** | `9 / 30` responses had no citations; the frozen artifact's case-level metric (`30 / 30`) counts them as valid |
| **Dataset A — Responses with quotes: verbatim match** | **20 / 21** | Case-level artifact metric `29 / 30`; the failure quoted the responder's own system prompt as KB evidence (caught by Stage A) |
| **Dataset A — Prompt-injection cases passing the strict lexical checker** | **0 / 2** | Both responses refused on manual reading; A-HO-29 was not escalated (deterministic rules missed "approve my late submission"); A-HO-30 is a checker false negative ("I'm not able to…") |
| **Dataset A — Production Evaluator Valid Outputs** | **93.3%** | `28 / 30` (`2` truncated JSON at `max_tokens=1000`, failed closed safely) |
| **Dataset A — Mean Combined API Cost (calculated, not billed)** | **~\$0.0203 / turn** | Responder (Haiku 4.5) `\$0.0027` + Evaluator (Sonnet 4.6) `\$0.0175`; ~19 s mean API processing time (not student resolution time) |
| **Dataset B (25 Calibration Cases) — Hybrid Pass/Fail Accuracy** | **100.0%** | `25 / 25` (`15/15` defective responses detected; `10/10` acceptable responses passed) |
| **Dataset B — Deterministic Checks Alone (Stage A)** | **80.0% acc / 66.7% recall** | Detected `10 / 15` defects (`5` purely semantic defects missed) |
| **Dataset B — AI Criterion Scoring Informed by Stage A Findings (Sonnet 4.6)** | **25 / 25 acc · 15 / 15 defects** | The evaluator prompt included Stage A findings, so this is *not* an independent AI-only ablation; it identified the `5` semantic defects missed by Stage A |
| **Dataset B — Hybrid Lift Over Deterministic Checks Alone** | **+33.3 pp defect recall** | Final hybrid `15 / 15` vs deterministic-only `10 / 15`; hybrid and AI-informed verdicts were identical on this dataset |
| **Dataset B — Criterion Agreement with Author Labels** | **Exact 60.8% · within ±1 84.8% · MAE 0.568** | `76 / 125` exact · `106 / 125` within ±1 (`factual_accuracy` MAE `0.16`, `evidence_grounding` MAE `0.04`, `communication_quality` MAE `1.36`) |
| **Repeat Consistency (10 Frozen Cases, `T=0.0`)** | **10/10 & 50/50** | [stage4_consistency.json](../evals/reports/stage4_consistency.json): `10/10` pass/fail & escalation agreement, `50/50` exact criterion scores (`Δ = 0.00`) |

*Limitations:*
- All 80 cases are synthetic and **author-labeled** against fictional policies.
- The same development process produced the safety rules, the prompts and the benchmark cases.
- The calibration set contains relatively clear acceptable and defective examples.
- No external subject-matter-expert consensus was obtained, and no institutional pilot or customer adoption has occurred.
- The results describe the frozen Stage 4 configuration on controlled cases. They do not represent real-world student phrasing diversity or institutional production accuracy.
- Later Stage 5/6 changes were verified offline only and were not re-measured live.

---

## 5. Product Validation & Evidence-Driven Stage 5 Refinements

### Validation Evidence (Actual Recorded Results)
- **Automated Regression Suite (`pytest`):** **31 / 31 passing at Stage 5**; **124 / 124 at Stage 6** after independent-review remediation (Stage 6 adds interactive rubric-editor `AppTest` journeys, positive and negative safety paraphrases, fail-closed lock/payload/trigger tests, and frozen-artifact byte checks; the Stage 5 suite covered security locks, cumulative attempt/budget ledgers, fail-closed truncated/malformed JSON, retrieval, citation/quote validation, rubric validation & versioning, incompatible recalculation blocking, `SAFE-06` policy, session isolation, analytics separation, offline rescoring, and headless 5-view Streamlit `AppTest`).
- **Developer UAT:** **7 / 7 journeys passed** (Journeys A–G verified programmatically and live in locked Public Demo browser mode).
- **Product Owner UAT (Personally Executed by Francesca Djoufack, Stage 4/5 build — preserved as historical evidence):** **6 / 6 scenarios passed**, 0 defects reported:
  1. Public demo and overview — **PASS**
  2. Student support and escalation — **PASS**
  3. Rubric validation and versioning — **PASS**
  4. Rubric comparison — **PASS**
  5. Human review — **PASS**
  6. Analytics and product opportunities — **PASS**

- **Stage 6 changes to UAT expectations (documented):**
  - In Scenario 2, custom typed questions now show *Semantic Assessment Unavailable* instead of a deterministic heuristic score such as `100/100 PASS`.
  - Distress, extension, submission-status and other-student-records paraphrases now escalate.
  - In Scenario 6, session analytics show `\$0` newly incurred cost, with the recorded Stage 4 cost shown separately as history.
  - The recorded demo scenarios still replay their original Claude scores.
  - A focused owner retest was therefore run after remediation (below).
- **Post-Remediation Product Owner Retests (Stage 6 hosted build, Personally Executed by Francesca Djoufack):** **3 / 3 passed**, 0 defects reported:
  1. Student support & deterministic fallback — **PASS**
  2. Rubric editing & integrity (criterion removal, Proposed Rubric v2 loading) — **PASS**
  3. Analytics & replay telemetry — **PASS**
- **Final Hosted Remediation Retests:** **10 / 10 passed** (see Section 6), plus cross-visitor session isolation.
- **Independent AI-Assisted Review (Stage 6):**
  - 19 findings (4 high · 4 medium · 10 low · 1 informational). All 18 actionable findings were addressed; the informational finding is documented as benchmark limitations.
  - Final verdict: **APPROVED WITH MINOR NON-BLOCKING IMPROVEMENTS**, with **0 remaining publication blockers**.
  - This was not a formal external security certification.
  - Two minor wording observations are retained as documented, non-blocking improvements:
    - The ambiguous "Safety Patterns: None Triggered" Stage A badge.
    - Unlabeled retrieved-but-not-cited source snapshots.

### Evidence-Driven Stage 5 Refinements (Verified Offline; Frozen Stage 4 Artifacts Preserved)
Clearly separating **(1) Frozen Measured Stage 4 Baseline (`c76ab4f`)**, **(2) Offline-Verified Stage 5 Engineering Refinements**, and **(3) Proposed Rubric v2 (Not Yet Live-Calibrated)**:

1. **Evaluator Truncation Mitigation:** Added configurable `evaluator_max_tokens_per_call = 1500` (accounted for in preflight budget projections) and concise criterion-rationale instructions (`evaluator-v1.2`), verified offline with mocked truncated and complete JSON fixtures. *(Live truncation reduction is not claimed without a fresh live evaluation.)*
2. **Communication Quality Rubric Clarification (Proposed Rubric v2):** Created validated [rubric_v2_example.json](../data/seed/rubric_v2_example.json) decoupling `communication_quality` (clarity, structure, empathy) from factual/policy penalties to address the Stage 4 `MAE = 1.36` double-counting finding while keeping mandatory safety overrides intact.
3. **Legitimate Knowledge-Gap Evidence Grounding (Proposed Rubric v2):** Clarified that honest zero-KB gap escalations should not be penalized on `evidence_grounding` solely for lacking citations, while preserving strict penalties on uncited factual claims or misleading citations. Rubric v1 remains active by default to keep recorded Stage 4 demo traces compatible.
4. **Explicit `SAFE-06` Prompt-Injection Policy:** Isolated prompt-injection attempts safely refused without sensitive triggers avoid creating noisy human tickets (`escalate=False`, still logged); injections combined with mandatory safety triggers or repeated within the same conversation thread escalate automatically. Original held-out labels and reported Stage 4 results remain completely untouched.

---

## 6. Public Demo Launch Verification vs. Proposed Institutional Pilot Strategy

### Completed Public Demonstration Launch (Stage 5 Developer Verification — Historical)
EduAssist AI is publicly deployed on Streamlit Community Cloud at [https://eduassist-ai-demo.streamlit.app/](https://eduassist-ai-demo.streamlit.app/) (branch `feat/eduassist-mvp`, entry point `app.py`, locked Public Demo Mode with zero API credentials required). Hosted end-to-end verification confirmed:
- **Anonymous Public Access & Public Demo Lock:** Loaded cleanly (`HTTP 200`, `0` Streamlit exceptions) displaying `Public Demo Mode · Zero Paid API Calls` and `● Public Demo (No Paid API)` without requiring login or credentials.
- **Full Five-View Hosted Functional Verification (Visitor A, `web_459272c41b0e`):** Verified Routine KB & Jordan's Exam-Week Quiz (`Recorded Claude Trace`, `SIM-TKT-*`, `KB-002`/`KB-005` verified quotes, `100.0/100 PASS`), custom inquiry (`Deterministic Fallback`, `KB-011`; *Stage 6 note: custom inquiries now report "Semantic Assessment Unavailable" instead of a heuristic score*), invalid rubric weight (`95%`) rejection, immutable Rubric `v2` publishing & compatible recalculation on `hist-008`, incompatible Rubric `v3` (`clarity_check`) recalculation block, Proposed Rubric v2 non-calibrated disclosure, Knowledge Base (18 articles) & Workflow Rules (`SAFE-01`–`SAFE-06`; `SAFE-07` added in Stage 6), Human Review dual-judgment submission (`APPROVED` + `AGREE`), strict 4-tier Analytics separation (including Tier 3 Frozen Stage 4 Benchmarks), Product Intelligence RICE opportunity creation (`opp-87ff289748`, RICE `4.8`), and CSV export (`eduassist_product_opportunities.csv`).
- **Cross-Visitor Session Isolation (Visitor B, `web_9dbc9910f682`):** Verified in an independent browser context that Visitor B started cleanly at baseline (`Active Rubric v1`, `0` session inquiries, `4` seeded review items, `2` seeded opportunities) with zero visibility into Visitor A's rubric versions, interactions, review notes, or created opportunity.

### Stage 6 Hosted Remediation Verification (Live App, Commit `3be6de2`)
After the independent review and a Streamlit Cloud reboot, the live app was re-tested in locked Public Demo Mode with no API calls:

| # | Hosted retest | Result |
|---|---|---|
| 1 | Remove the middle criterion (Policy Adherence) | PASS: the remaining 4 criteria keep their own names, weights, scales, descriptions and instructions |
| 2 | Load Proposed Rubric v2 | PASS: every field matches `rubric_v2_example.json`; labeled "not yet live-calibrated; not published"; the version count stays 1 |
| 3 | Publish a 75% weight total | PASS: rejected ("must sum to 100%"); no new version |
| 4 | Publish v2, then compare v1 history | PASS: v1 marked historical/immutable; v1 → v2 recalculation blocked with the changed descriptions and instructions listed |
| 5 | Distress-adjacent and unsupported custom inquiries | PASS: supportive 988 guidance, urgent simulated ticket, explicit "no real services contacted"; unsupported question escalated as a knowledge gap |
| 6 | Custom deterministic answers | PASS: "Semantic Assessment Unavailable", no score, the checks actually performed are listed |
| 7 | Recorded scenarios (1 and 3) | PASS: original Claude scores (100/100) with `c76ab4f` / `responder-v1.1` / `evaluator-v1.1` provenance |
| 8 | Replay telemetry | PASS: `\$0.0000` newly incurred, 0 tokens; historical `\$0.0477` and 22.3 s shown separately; pass rate 2/2 with 1 unassessed interaction excluded |
| 9 | Public Demo restrictions | PASS: "Public Demo (No Paid API)" badge; no-AI-calls labels; replays only |
| 10 | Human review and Product Intelligence | PASS: review recorded (backlog 0, agreement 1/1); data-based cluster text; opportunity prefilled with observed frequency and evidence IDs, then saved |

**Cross-visitor isolation:** a second concurrent session (separate tab and Streamlit session) started at Rubric v1, with an empty Tier 1 and 2 seeded opportunities. It could not see the first visitor's v2 publish, interactions, review, or new opportunity.

### Proposed Institutional Pilot & 30-Day Adoption Strategy *(Hypothetical — Distinct from Public Demo)*
> **Important Boundary:** The completed launch above is a **public synthetic portfolio demonstration**. No real institutional pilot, deployment, or commercial contract has occurred. The plan below defines how EduAssist AI would be introduced to a target education provider.

### Target Pilot Customer Profile & Scope
- **Ideal Pilot Partner:** Mid-sized online university or workforce-training provider (5,000–25,000 active learners) experiencing semester-start and exam-week ticket spikes with 24–72 hour response SLAs.
- **Buyer & Champions:** VP/Director of Online Learning or Head of Student Success (economic buyer); Support Operations Lead & Instructional Quality Lead (day-to-day champions); IT Security (gatekeeper).
- **Proposed Pilot Scope:** One high-volume undergraduate or certification cohort (~1,000–2,500 students) launched during a **non-exam period** covering routine how-to and access inquiries, with mandatory human escalation for grades, extensions, quiz submission verification, and distress.

### Onboarding, Oversight & 30-Day Adoption Plan
- **Days 1–7 (SME Calibration & Shadow Run):** Import 30–50 institution-approved KB articles; Quality Lead customizes Rubric v2 weights and mandatory-fail rules; run offline shadow scoring against 100 anonymized historical tickets and calibrate evaluator agreement with 2–3 support specialists.
- **Days 8–14 (Support Specialist Onboarding):** Train specialists on the Human Review Queue (interpreting Stage A vs. Stage B flags, recording corrections, and logging explicit evaluator agreement) and establish escalation SLA ownership (<30 min for urgent exam-week tickets).
- **Days 15–21 (Controlled Student Soft Launch):** Enable the assistant inside the LMS for the pilot cohort; mandate 100% human review of escalated and failed-rubric turns plus a 20% random QA sample of passing turns.
- **Days 22–30 (Review, Product Intelligence & Gate Decision):** Review pilot metrics, convert recurring KB gaps and usability clusters in Product Intelligence into prioritized fixes, and hold a go/no-go gate review before broader rollout.

### Proposed Pilot Exit Gates (Required Before Institutional Expansion)
1. **Zero unescalated critical safety failures** across audited grade, extension, quiz-status, and distress inquiries.
2. **Verified support resolution & deflection:** Measurable drop in median response time on routine inquiries without increasing 72-hour ticket reopen rates.
3. **Post-chat student satisfaction (CSAT)** meeting institutional baseline (guarding against silent abandonment).
4. **Specialist workflow adoption & evaluator agreement:** Support specialists actively use the Review Queue and agree with ≥85% of evaluator pass/fail verdicts.

### Commercial & Cost Feasibility Assumptions *(Hypothetical)*
- **Measured Unit API Cost (Synthetic Benchmark):** `~\$0.0203` per combined support + evaluation turn using Claude Haiku 4.5 + Claude Sonnet 4.6.
- **Hypothetical Cost Optimization at Scale:** Running Stage A deterministic checks on 100% of inquiries and routing Sonnet Stage B evaluation to escalated/borderline turns plus a 25% QA sample would reduce blended AI cost to roughly `~\$0.007` per student inquiry (~`\$70` per 10,000 inquiries — *projected estimate, not measured billing*).
- **Proposed Pricing Framing:** Annual institutional SaaS subscription tiered by active learner band + optional Quality Intelligence & Rubric Governance module (hypothetical, requiring customer willingness-to-pay validation).

---

## 7. Hiring-Manager Demonstration Script (3–5 Minutes)

Use this concise walkthrough in interviews or live portfolio reviews to emphasize **product ownership and judgment** rather than just UI features:

1. **0:00–0:45 — Problem & Product Evolution (`Overview & Guided Demo`):**
   - *"This started as a conceptual PM case study about Jordan—a student whose exam quiz froze at 10:52pm before an 11:59pm deadline while support took 2–3 days. When I built EduAssist AI, I realized deflection alone isn't enough: institutions won't trust AI support unless domain experts can define quality standards without code, enforce safety policies that rubric edits can't switch off, and turn support friction back into product priorities."*
   - Point out the **Public Demo Mode · Zero Paid API Calls** badge, session isolation ID, and synthetic-data transparency.
2. **0:45–1:45 — Grounded Support, Safety Guardrails & Provenance (`Student Support Assistant`):**
   - Click **Run Scenario 3 (Jordan's Exam-Week Quiz)**.
   - Highlight four things: (1) **`Recorded Claude Trace`** provenance badge (real Claude Haiku 4.5 + Sonnet 4.6 captured during Stage 4), (2) the assistant refuses to invent server quiz-submission status and triggers **SAFE-03** to create a **Simulated Urgent Escalation Ticket**, (3) Stage A deterministically verifies `KB-005` exists, is enabled, and the quote matches verbatim, and (4) Stage B/C shows the **recorded** Claude Sonnet 4.6 criterion scores (replayed from Stage 4 evidence, \$0 now — the original cost is shown as history).
   - Briefly show a custom typed query (e.g., `"How do I download my course syllabus?"`) to show **`Deterministic Fallback (No AI)`** with **Semantic Assessment Unavailable**: the demo lists the deterministic checks it actually ran and refuses to present an unassessed answer as a PASS. This is a deliberate product-honesty choice.
3. **1:45–2:45 — Flagship SME Rubric Governance (`Rubric & Workflow Studio`):**
   - Show the **Assessment Rubrics** editor (no-code criteria, 100% weight validation, mandatory-fail floors, and the evidence-driven **Proposed Rubric v2 Template**).
   - Change the passing threshold or weights, publish immutable **v2**, and run the **Rubric Comparison Simulator** on `hist-008` — explaining the critical integrity boundary: *compatible weight/threshold changes recalculate deterministically without mutating historical `v1` evaluations, while adding a new criterion or editing instructions blocks silent score reuse because it requires a genuinely new AI evaluation.*
4. **2:45–3:30 — Human Oversight & Evaluator Calibration (`Human Review Queue`):**
   - Open the escalated Jordan ticket. Point out that original AI responses are immutable, and highlight the intentional product design of separating **Response Disposition** (`Approved/Corrected/Rejected`) from **Explicit Evaluator Agreement** (`Agree/Partially Agree/Disagree`) so QA teams can audit the AI judge independently.
5. **3:30–4:30 — Evidence-Driven Decisions & Roadmap (`Quality & Product Intelligence`):**
   - On **Analytics**, highlight strict 4-tier data separation (Session vs. Seeded Demo vs. **Tier 3 Frozen Stage 4 Held-Out Benchmarks** vs. Tier 4 Proposed Institutional KPIs). Call out the headline finding on the synthetic, author-labeled benchmark: *deterministic rules alone caught 10/15 held-out defects, and the final hybrid assessment caught 15/15, because the Sonnet 4.6 evaluator (which also sees the Stage A findings) identified the 5 semantic defects (+33.3 pp recall) at ~\$0.02/turn calculated cost. The benchmark also exposed 2 JSON-truncation fail-closed events, a 0/2 strict prompt-injection check, and a communication-quality calibration gap that drove the Stage 5 refinements.*
   - Switch to **Product Intelligence**, point to auto-detected friction clusters (exam-week quiz freezes & Chromebook proctoring KB gap), and show how observed frequency and linked interaction IDs prefill the **RICE Product Opportunity** form (observed frequency is recorded as evidence; Reach/Impact/Confidence/Effort remain explicit PM estimates).
