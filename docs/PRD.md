# EduAssist AI — Product Requirements, Strategy & Discovery Document (PRD)

**Product:** EduAssist AI — Learning Support & Quality Intelligence Platform  
**Status:** Stage 2 Approved Baseline (Implementation Branch `feat/eduassist-mvp`)  
**Origin:** Evolved from the conceptual case study archived verbatim at [original-concept-case-study.md](./original-concept-case-study.md)  
**Data & Scope Notice:** Personal AI Product Management portfolio product using fictional institutional policies and synthetic student inquiries. No real student accounts, academic records, customer interviews, or institutional deployments are claimed.

---

## 1. Product Vision & Strategy

### Vision
Enable online education providers to resolve routine student inquiries instantly **without sacrificing policy accuracy, human oversight, or product learning**—by unifying grounded AI support, no-code expert assessment rubrics, hybrid evaluation, human review, and product intelligence in one transparent workflow.

### Strategic Shift from Concept Case Study to Working Product
The original conceptual case study framed an AI assistant that deflects routine student tickets and hands off edge cases to humans. While necessary, deflection alone creates two failure modes in real education operations:
1. **Unmonitored AI quality risk:** Institutions cannot trust an AI support agent unless subject-matter experts (SMEs) can inspect, define, and version what "a good, policy-safe answer" means without asking engineers to rewrite code.
2. **Wasted operational signal:** Frontline support chats contain the clearest evidence of broken UX, missing help documentation, and policy confusion—yet support transcripts rarely translate into prioritized product opportunities.

EduAssist AI closes both gaps by pairing a **cautious, knowledge-grounded support assistant** with a **Configurable Assessment Rubric Builder**, a **three-stage Hybrid AI Evaluation Engine**, an **immutable Human Review Queue**, and a **Product Intelligence workspace**.

### Positioning & Differentiation

| Category | Typical Capabilities | Gap EduAssist AI Addresses |
|---|---|---|
| **Generic Helpdesk / RAG Chatbot** | Answers FAQs from docs; black-box confidence scores | No SME-authored assessment rubrics, weak deterministic policy enforcement, no systematic quality audit trail |
| **LMS Built-in Ticketing** | Captures forms/emails; queues tickets for 2–3 days | No instant grounded resolution, no AI quality scoring, manual escalation triage |
| **Enterprise Document Compliance Automation (e.g., ProcureAI)** | Document ingestion & deterministic rule verification | EduAssist AI is distinct: conversational support + no-code SME rubric authoring + calibrated AI-as-judge evaluation + product discovery intelligence |

### Business Value Proposition
- **For Education Operations & Support Leaders:** Reduce repetitive queue load while enforcing strict institutional guardrails on grades, deadlines, and student welfare.
- **For Quality Leads & SMEs:** Encode institutional standards directly into versioned rubrics and audit AI quality transparently.
- **For Product Teams:** Convert recurring student pain points, escalation spikes, and knowledge gaps into evidence-backed roadmap opportunities.

---

## 2. Problem Definition, Research Evidence & Assumptions

### Problem Statement
Students on online learning platforms face multi-day waits for routine support—especially during semester starts and exam weeks—causing missed deadlines and frustration. Meanwhile, education providers hesitate to automate student support because ungrounded AI responses risk giving harmful advice on grades or deadlines, and existing support tools provide no structured way for domain experts to evaluate AI quality or feed recurring student friction back to product teams.

### Published Research vs. Hypothetical Assumptions
To maintain strict intellectual honesty, real published evidence is separated from unvalidated hypotheses:

| Type | Evidence / Statement | Validation Status |
|---|---|---|
| **Published Research** | Georgia State University's AI assistant (*Pounce*) handled **50,000+ student messages** with **fewer than 1%** requiring staff intervention ([Campus Technology, 2017](https://campustechnology.com/articles/2017/03/07/using-ai-chatbots-to-freeze-summer-melt-in-higher-ed.aspx?p=1)). | Real published evidence |
| **Published Research** | Randomized controlled trial of *Pounce* showed a **21.4% reduction in summer melt** ([Harvard Graduate School of Education, 2017](https://www.gse.harvard.edu/news/uk/17/04/smarter-tech-smooth-path-college)). | Real published evidence |
| **Published Research** | Unresolvable queries in *Pounce* were escalated to human staff (same sources). | Real published evidence |
| **Unvalidated Assumption A1** | Repeat how-to and access questions account for the majority of routine support volume on a typical LMS. | Hypothetical — requires real ticket audit |
| **Unvalidated Assumption A2** | Students prefer immediate, citation-backed guidance over waiting for a human for routine issues, while preferring fast human escalation for grade/deadline issues. | Hypothetical — requires student interviews |
| **Unvalidated Assumption A3** | Support quality leads will adopt a no-code rubric editor to govern AI responses rather than relying solely on engineering prompt changes. | Hypothetical — requires SME usability testing |
| **Unvalidated Assumption A4** | Aggregating low-scoring and escalated topics surfaces actionable product opportunities faster than manual ticket sampling. | Hypothetical — requires pilot validation |

*No customer interviews, institutional pilots, student CSAT surveys, or commercial revenue figures are fabricated or claimed in this project.*

---

## 3. Target Users & Jobs to Be Done (JTBD)

### MVP Prioritized Personas

| Persona | Priority | Primary Job to Be Done | Key Workflow in EduAssist AI |
|---|---|---|---|
| **Student** | Primary (MVP) | *"When I'm blocked on an assignment, quiz, or login right before a deadline, give me an accurate, verifiable step-by-step answer immediately—or route me to a human with my full context so I don't miss my deadline."* | Student Support Assistant |
| **Subject-Matter Expert (SME) / Quality Lead** | Primary (MVP) | *"When institutional support policies or quality bars evolve, let me define, weight, test, and version evaluation criteria directly—without writing code or breaking historical score records."* | Rubric & Workflow Studio |
| **Support Specialist / Quality Reviewer** | Primary (MVP) | *"When an inquiry is escalated or fails a quality rubric, show me the full transcript, cited policy excerpts, and criterion breakdown so I can resolve accurately, correct flawed responses, and audit the AI evaluator."* | Human Review Queue |
| **Product Manager** | Secondary / Lightweight (MVP) | *"When students repeatedly hit the same friction, escalations, or missing documentation, surface the patterns with evidence so I can prioritize concrete product improvements."* | Quality & Product Intelligence |

### Merged / Deferred Roles
- **Education Administrator:** Merged into Rubric & Workflow Studio (KB & rule management) and Quality & Operational Analytics—avoiding redundant dashboards or complex RBAC in MVP.
- **Teachers / Instructors:** Deferred to Post-MVP (consistent with the original case study's student-first prioritization).

---

## 4. Reassessed RICE Prioritization & Scope Tradeoffs

The original conceptual case study prioritized 6 chatbot features. Reassessing RICE for **EduAssist AI** accounts for two learnings: (1) institutional trust requires configurable quality evaluation and policy governance, and (2) real account mutations (password resets) and LMS APIs are unsafe/out-of-scope for a synthetic portfolio build.

Scale: Reach (1–10), Impact (1–3), Confidence (0–100%), Effort (person-weeks), `RICE = (Reach × Impact × Confidence) / Effort`.

| Capability | Original Case Study? | Reach | Impact | Confidence | Effort | RICE | MVP Decision & Rationale |
|---|---|---:|---:|---:|---:|---:|---|
| **Deterministic Guardrails & Human Escalation** | Yes (RICE 8.1) | 8 | 3 | 95% | 2.0 | **11.4** | **Must-Have:** Safety net for grades, extensions, distress, and unsupported claims |
| **Grounded How-To Support + Citation Checks** | Yes (RICE 5.3) | 10 | 2.5 | 85% | 2.5 | **8.5** | **Must-Have:** Solves highest-volume student questions transparently |
| **Configurable Assessment Rubric Builder & Versioning** | New (Flagship) | 7 | 3 | 90% | 2.5 | **7.6** | **Must-Have:** Core differentiator; turns expert judgment into auditable rules |
| **Hybrid AI Evaluation Engine (3-Stage)** | New (Flagship) | 8 | 3 | 85% | 3.0 | **6.8** | **Must-Have:** Measures quality reliably with deterministic overrides |
| **Human Review Queue (Immutable Audit)** | Expanded | 7 | 2.5 | 90% | 2.5 | **6.3** | **Must-Have:** Closes HITL loop and captures explicit evaluator-agreement signal |
| **Simulated Password-Reset Guidance & Ticket Flow** | Reframed (was 7.2) | 8 | 1.5 | 95% | 1.0 | **11.4** | **Must-Have (Reframed):** Demonstrates safe identity handling without live account mutations |
| **Quality Analytics & Lightweight Product Intelligence** | New | 6 | 2 | 85% | 2.0 | **5.1** | **Must-Have:** Connects operational quality data to RICE-prioritized product opportunities |
| **Rubric Comparison & Re-Scoring Preview** | New | 6 | 2 | 85% | 1.5 | **6.8** | **Should-Have (Included in MVP):** Demonstrates deterministic recalculation vs. live re-eval boundary |
| **Live LMS Quiz-Submission Verification** | Yes (RICE 1.3) | 5 | 3 | 40% | 6.0 | **1.0** | **Deferred:** Requires institutional LMS API & student auth |
| **Teacher / Instructor Support Workflows** | Yes (RICE 1.1) | 4 | 1 | 80% | 3.0 | **1.1** | **Deferred:** Lower urgency than student deadline blockers |
| **Multilingual Support** | Yes (RICE 0.5) | 3 | 2 | 50% | 6.0 | **0.5** | **Deferred:** High evaluation & translation QA overhead |

### Key Product Tradeoffs Documented
1. **Simulated vs. Automatic Password Reset:** The original concept included automatic password resets. For an unauthenticated synthetic portfolio product, executing account mutations or sending external emails would violate responsible security boundaries. Reframing this as a clearly labeled *Simulated Password-Reset Guidance & Escalation Workflow* teaches identity-verification rules (reset links only to account email on file; no identity override in chat) safely.
2. **Cautious Escalation vs. Aggressive Deflection:** False confidence on grade/quiz issues harms students far more than a conservative human handoff. Critical policy triggers always escalate programmatically and cannot be overridden by rubric weights.
3. **Deterministic Lexical Retrieval vs. Vector Database RAG:** A ~18-article curated synthetic KB does not justify vector database complexity. Deterministic BM25-style retrieval is 100% transparent, debuggable, and testable—and clearly distinguishes source existence from semantic support.
4. **Lightweight Product Intelligence vs. Full Issue Tracker:** Product Intelligence provides structured pattern detection and a RICE-scored opportunity list without turning the app into a Jira clone.
5. **Single-Workspace Role Navigation vs. Institutional RBAC:** Five clearly structured views allow hiring managers and reviewers to explore all journeys frictionlessly while disclosing the absence of institutional authentication.

---

## 5. MVP Scope & Explicit Non-Goals

### In Scope (MVP)
- Five-view B2B SaaS-grade Streamlit application:
  1. `Overview & Guided Demo`
  2. `Student Support Assistant` (6 preconfigured demo scenarios incl. Jordan's exam-week quiz, plus custom input)
  3. `Rubric & Workflow Studio` (`Assessment Rubrics`, `Knowledge Base`, `Workflow & Guardrail Rules`)
  4. `Human Review Queue`
  5. `Quality & Product Intelligence` (`Quality & Operational Analytics`, `Product Intelligence`)
- Immutable versioned rubrics, deterministic score recalculation vs. explicit incompatible-change detection.
- Three-stage Hybrid AI Evaluation pipeline + fail-safe Public Demo Mode (zero API keys) + opt-in local Live Claude API Mode.
- Session-isolated SQLite persistence with immutable AI outputs and separate human review records.
- Reproducible offline evaluation harness (`evals/`) with frozen synthetic Dev/Held-Out splits (Dataset A: ~45 cases; Dataset B: ~35 cases).

### Explicit Non-Goals
- No real student records, LMS API integrations, live password resets, or outbound emails.
- No FERPA compliance certification or production SLA claims.
- No multi-tenant SSO/RBAC or external helpdesk/Jira integrations.
- No paid API calls in Public Demo Mode or during Stages 2–3.
- No treating LLM-as-judge output as self-proving ground truth.

---

## 6. Core User Journeys

1. **Journey 1 — Student Routine Support & Grounded Verification:** Student asks a how-to question → System classifies intent, retrieves active KB articles, generates cited answer → Hybrid Evaluator verifies citations, quote match, policy adherence, and rubric score → Passes without escalation → Logged to Analytics.
2. **Journey 2 — Exam-Week Quiz Blocker (Jordan's Scenario) & Mandatory Escalation:** Student reports a quiz stuck at Submit before an 11:59pm deadline → Deterministic guardrails detect unavailable institutional quiz-status / deadline risk → Assistant provides safe immediate troubleshooting tips without inventing submission status, and automatically creates a clearly labeled simulated Priority Escalation Ticket with full transcript → Routed to Human Review Queue.
3. **Journey 3 — SME Rubric Authoring, Versioning & Impact Comparison:** Quality Lead edits criterion weights, threshold, or mandatory-fail rules in Rubric & Workflow Studio → Validation enforces 100% weight sum and schema integrity → Publishes immutable `v2` (historical `v1` evaluations stay untouched) → Runs Comparison view: sees live deterministic recalculation when criteria/scales are compatible, or a clear notice that a new live AI evaluation is required when instructions/criteria/scales changed.
4. **Journey 4 — Human Review → Evaluator Calibration → Product Opportunity:** Support Specialist opens escalated/failed interaction in Human Review Queue → Inspects transcript, cited KB text, and criterion scores → Records response outcome (`Approved` / `Rejected` / `Corrected`) AND an **explicit Evaluator Agreement judgment** (`Agree` / `Partially Agree` / `Disagree`) + notes → Product Manager views recurring friction & KB gaps in Product Intelligence and promotes a RICE-scored Product Opportunity.

---

## 7. Functional & Non-Functional Requirements

### Functional Requirements
- **FR-01 (Multi-Turn Support Chat):** Maintain conversation context across turns, track intent, display execution-mode badge, and offer 6 preconfigured scenarios.
- **FR-02 (Knowledge Retrieval & Citation Validation):** Retrieve ranked active KB articles, verify cited article IDs exist and are enabled, verify quoted evidence substrings against source text, and record source version snapshots.
- **FR-03 (Simulated Password Reset & Safe Actions):** Handle password-reset inquiries via clearly labeled simulated guidance/ticket flows without mutating accounts.
- **FR-04 (Fixed Safety Policies vs. Configurable Workflow Rules):** Enforce fixed programmatic safety policies (deterministic when a recognized pattern triggers; detection coverage is pattern-based and not exhaustive) (grade disputes, private student records, deadline exceptions, distressed student, prompt injection, unsupported account mutation) separately from configurable business workflow rules (supported categories, optional escalation triggers, minimum score threshold, evidence requirement).
- **FR-05 (Simulated Ticket Creation):** Generate structured simulated escalation tickets containing full conversation context, escalation reason(s), priority, and timestamp.
- **FR-06 (Knowledge Base CRUD):** View, search, create, update, and enable/disable synthetic KB articles with version tracking and policy category tags.
- **FR-07 (No-Code Rubric Builder):** Create/edit criteria (name, description, weight, scale min/max, instructions, evidence requirement, mandatory-fail threshold), set passing threshold, validate strict 100% weight sum and schema constraints, and publish immutable rubric versions.
- **FR-08 (Rubric Version History & Comparison):** Display version history; preserve historical evaluation rubric references; provide comparison tool explicitly distinguishing valid deterministic recalculation from incompatible rubric changes requiring live re-evaluation.
- **FR-09 (Three-Stage Hybrid Evaluator):** Run Stage A deterministic checks, Stage B structured criterion scoring (live Claude adapter or labeled demo/deterministic fixture), and Stage C deterministic weighted aggregation with mandatory-fail and missing-score failure handling.
- **FR-10 (Human Review Workspace):** Queue filtering, full context inspection, immutable AI record preservation, separate human decision record with explicit response disposition (`Approved`/`Rejected`/`Corrected`), corrected response text, notes, self-declared reviewer name, and **separate explicit evaluator agreement judgment**.
- **FR-11 (Quality & Operational Analytics):** Compute metrics with explicit formulas, safe zero-denominator handling, and strict separation of Recorded Session, Seeded Demo History, Measured Benchmarks, and Proposed Institutional KPIs.
- **FR-12 (Product Intelligence):** Aggregate recurring issues, escalation reasons, KB gaps, and low-scoring categories; support creating and RICE-prioritizing lightweight Product Opportunities distinguishing observed frequency from estimated impact/effort/confidence.
- **FR-13 (Reproducible Offline Evaluation Harness):** CLI runner scoring Dev and frozen Held-Out splits for Dataset A (support/routing) and Dataset B (evaluator calibration) without exposing ground truth to runtime modules.

### Non-Functional Requirements
- **NFR-01 (Fail-Safe Public Demo):** Never execute paid API calls in Public Demo Mode even if `ANTHROPIC_API_KEY` is present in the environment.
- **NFR-02 (Session Isolation):** Each browser session operates on its own isolated SQLite database cloned from read-only seed fixtures.
- **NFR-03 (Data Integrity & Auditability):** Never overwrite historical AI responses, evaluations, or published rubric versions.
- **NFR-04 (Reliability & Safe Failure):** Bounded retries, explicit timeouts, strict Pydantic validation of all model outputs, and graceful fail-closed behavior (invalid evaluations never silently pass).
- **NFR-05 (Accessibility & SaaS UX):** Consistent visual hierarchy, accessible contrast, meaningful empty states, transparent mode badges, and clear validation errors.
- **NFR-06 (Maintainability & Portability):** Pure Python 3.12+ compatible code, clean separation of domain services from Streamlit UI, and Streamlit Community Cloud readiness.

---

## 8. Key Acceptance Criteria (Gherkin)

1. **Mandatory Escalation (Fixed Safety Policies, recognized phrasings):**  
   *Given* a student requests a grade change, deadline extension, or asks whether a timed-out quiz was recorded, *when* the support workflow executes, *then* the deterministic guardrail flags a mandatory escalation, the assistant refuses to fabricate institutional status or grant exceptions, a simulated escalation ticket with full context is created, and the interaction appears in the Human Review Queue regardless of rubric weight edits.
2. **Rubric Validation & Immutable Versioning:**  
   *Given* an SME edits a rubric so criterion weights total 95%, *when* they attempt to publish, *then* validation rejects the configuration with a clear error. *When* weights total 100% and they publish, *then* a new version (`vN+1`) is created while all prior evaluations continue referencing `vN` with unchanged scores.
3. **Incompatible Rubric Comparison Honesty:**  
   *Given* an existing evaluation scored under `v1`, *when* an SME compares it against `v2` that only changed weights or thresholds, *then* the app deterministically recalculates the weighted score and pass/fail outcome. *When* `v2` adds a new criterion, alters a scoring scale, or changes evaluation instructions, *then* the app refuses to reuse incompatible criterion scores and states that a new live AI evaluation is required.
4. **Invalid Citation / Evidence Handling:**  
   *Given* an AI response cites a nonexistent or disabled KB article ID or includes a quote not present in the cited article, *when* Stage A runs, *then* citation/quote validation records an explicit failure, flags the response as unsupported, and prevents an unreviewed pass.
5. **Evaluator Agreement Separation:**  
   *Given* a reviewer inspects an escalated interaction where the AI gave a poor response and the evaluator correctly marked it `FAIL`, *when* the reviewer records `Response Disposition = Corrected` and `Evaluator Agreement = Agree`, *then* analytics counts the response as corrected while accurately recording that the human *agreed* with the AI evaluator's judgment.
6. **Fail-Safe Public Demo:**  
   *Given* `EDUASSIST_EXECUTION_MODE=demo` and `ANTHROPIC_API_KEY` happens to be set, *when* any UI action runs, *then* zero external API calls occur, every displayed output carries an accurate `Recorded Claude Trace`, `Synthetic Demo Fixture`, or `Deterministic Fallback (No AI)` badge, and any interaction without a compatible recorded assessment is labeled *Semantic Assessment Unavailable* rather than scored or passed.

---

## 9. Product Success Metrics & Data-Source Separation

Every metric in EduAssist AI carries an explicit denominator and data-source label. Incompatible sources are **never** merged into blended headline numbers.

| Metric | Formula & Denominator | Data Source Tier |
|---|---|---|
| **Rubric Pass Rate** | `Evaluations with PASS / Total completed evaluations` (`N/A` if 0) | Tier 1 (Recorded Session) & Tier 2 (Seeded Demo History — shown separately) |
| **Escalation Rate** | `Escalated interactions / Total inquiries` | Tier 1 / Tier 2 (separate) |
| **Human Review Backlog** | `Count of interactions with status = Needs Review` | Tier 1 / Tier 2 |
| **Evaluator-vs-Human Agreement Rate** | `Reviews with explicit agreement = Agree / Total reviews with explicit agreement judgment` | Tier 1 / Tier 2 |
| **Policy Violation & Unsupported Rates** | `Flagged evaluations / Total evaluations` | Tier 1 / Tier 2 |
| **Routing F1 & Missed Mandatory Escalation Rate** | `FN / (TP + FN)` on held-out mandatory-escalation cases | Tier 3 (Measured Stage 4 AI Benchmarks) |
| **Evaluator Defect-Detection Recall** | `True Fails Caught / All Ground-Truth Fail Cases` | Tier 3 (Measured Stage 4 AI Benchmarks) |
| **Mean Latency & API Spend** | Measured duration (ms) & actual token-priced USD | Tier 3 (Live / Benchmark Runs) |
| **Ticket Deflection, Student CSAT, Time-to-Resolution, Contract Renewal & Expansion** | Real institutional pilot & renewal cohorts | Tier 4 (**Proposed Institutional KPIs** — not measurable in portfolio app) |

---

## 10. Post-MVP Roadmap & Proposed Institutional Adoption Model

### Post-MVP Roadmap
- **Phase 2 (Pilot Readiness):** Read-only LMS/SIS connectors (quiz submission status, assignment deadlines), institutional SSO/RBAC, live student CSAT pulse, and supervisor QA calibration workflows.
- **Phase 3 (Scale & Expansion):** Instructor/teacher support workflows, semantic hybrid retrieval (lexical + embeddings) if KB exceeds ~200 articles, multilingual evaluation rubrics, and scheduled drift monitoring.

### Proposed Business Model & Adoption Plan *(Hypothetical Commercial Framing)*
- **Target Buyer:** VP/Director of Online Learning or Head of Student Success; IT Security and Support Lead as key evaluators.
- **Proposed Pricing Model:** Annual institutional SaaS subscription tiered by enrolled student band + optional enterprise QA/analytics tier (hypothetical, unvalidated).
- **Pilot Rollout Strategy:** (1) Offline historical-ticket shadow evaluation against SME-authored rubric → (2) Controlled off-peak pilot (avoiding exam weeks) with mandatory human review of low-confidence/escalated tickets → (3) Full launch only when missed-escalation rate, response accuracy, and pilot student satisfaction meet agreed exit gates.
