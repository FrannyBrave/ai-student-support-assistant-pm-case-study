# EduAssist

EduAssist is a learning-support application for education teams that need AI answers held to institutional policy. Students receive knowledge-base-grounded guidance; subject-matter experts publish the rubric that scores each answer; reviewers approve, correct, or reject it in a queue that preserves the original AI output.

The hosted demo is locked in public-demo mode: recorded Claude traces, deterministic checks, and a separate database per visitor, with no Anthropic API key.

**Live demo:** [https://eduassist-ai-demo.streamlit.app/](https://eduassist-ai-demo.streamlit.app/)

[![Live EduAssist demo: overview dashboard, guided role walkthroughs, student support scenarios, the rubric studio knowledge base, and the human review queue](docs/demo/eduassist-demo.gif)](https://eduassist-ai-demo.streamlit.app/)

[![CI](https://github.com/FrannyBrave/ai-student-support-assistant-pm-case-study/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/FrannyBrave/ai-student-support-assistant-pm-case-study/actions/workflows/ci.yml?query=branch%3Amain)
[![Tests](https://img.shields.io/badge/tests-131%20passing-brightgreen)](https://github.com/FrannyBrave/ai-student-support-assistant-pm-case-study/actions/workflows/ci.yml?query=branch%3Amain)
[![License: view-only, all rights reserved](https://img.shields.io/badge/license-view--only%20%C2%B7%20all%20rights%20reserved-blue)](LICENSE)
![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![Streamlit](https://img.shields.io/badge/Streamlit-FF4B4B?logo=streamlit&logoColor=white)
![Claude API](https://img.shields.io/badge/Claude_API-Anthropic-191919)
![Qdrant](https://img.shields.io/badge/Qdrant-hybrid%20retrieval-DC244C)

Northstar Online Learning, the institution inside the app, is fictional. Inquiries, policies, and benchmark cases are synthetic. This repository does not claim student records, an institutional pilot, or customer outcomes.

Built by Francesca Djoufack · [github.com/FrannyBrave](https://github.com/FrannyBrave)

## Screens

The app has five views: Overview, Student Support Assistant, Rubric & Workflow Studio, Human Review Queue, and Quality & Product Intelligence.

![Overview and guided demo](docs/screenshots/01_overview.png)

![Student support assistant with a grounded assessment](docs/screenshots/02_student_support_assistant.png)

![Configurable assessment rubric builder](docs/screenshots/03_rubric_builder.png)

![Side-by-side rubric version comparison](docs/screenshots/04_rubric_comparison.png)

![Human review queue](docs/screenshots/05_human_review_queue.png)

![Quality analytics with measured benchmarks kept separate from session data](docs/screenshots/06_quality_analytics_benchmarks.png)

![Product intelligence with RICE-scored opportunities](docs/screenshots/07_product_intelligence_rice.png)

## What it does

```mermaid
flowchart LR
    UI["Streamlit"] --> ORCH["Support orchestrator"]
    KB["Knowledge base"] --> ORCH
    ORCH --> SAFE["Fixed safety checks"]
    ORCH --> RESP["Claude response or recorded trace"]
    RUB["Versioned rubric"] --> EVAL["Hybrid evaluation"]
    SAFE --> EVAL
    RESP --> EVAL
    EVAL --> REV["Human review"]
    REV --> DB["Session-isolated SQLite"]
```

### Rubric engine

Subject-matter experts author criteria, descriptions, weights, scales, instructions, evidence rules, a passing threshold, and mandatory-fail floors. Weights must sum to 100. Publishing creates an immutable next version and leaves historical evaluations on the version that scored them. Weight, threshold, and floor changes can be recalculated in pure Python and are labeled as recalculations. Adding or removing criteria, or changing names, descriptions, scales, instructions, or evidence rules, blocks silent score reuse. Historical interactions, evaluations, and reviews are append-only in the application and through SQLite triggers.

### Evaluation harness

Scoring is three stages:

1. **Deterministic checks** confirm citation existence, verbatim quote containment, and the fixed safety policies below. They establish that a citation exists and that a quote appears in the source. They do not establish semantic relevance or factual completeness.
2. **Structured model scoring** asks a separate evaluator, Claude Sonnet 4.6 (`claude-sonnet-4-6`), for per-criterion JSON scores, quotes, and rationales. The prompt includes the deterministic findings, so those scores are informed by the checks. In the public demo this stage replays a recorded Claude assessment when the configuration is compatible. Otherwise every criterion is marked not assessed. The support responder, when live, is Claude Haiku 4.5 (`claude-haiku-4-5-20251001`).
3. **Aggregation** is pure Python: weighted normalization, the passing threshold, and mandatory-fail floors. Malformed, truncated, mis-versioned, or wrongly typed evaluator output fails closed. A result that was not semantically assessed cannot pass. Custom questions in the public demo are labeled **Semantic Assessment Unavailable**.

Offline datasets, runners, and frozen reports live in [`evals/`](evals/README.md). Ground-truth labels are not imported by the runtime.

### Human review

The queue keeps the student inquiry, the AI response, source snapshots, and the rubric scorecard separate from the review. A review records a disposition (`approved`, `corrected`, or `rejected`) and, independently, evaluator agreement (`agree`, `partially_agree`, or `disagree`). Reviews are append-only.

### Safety

Seven policies are fixed in code. Rubric weights and workflow toggles cannot turn them off. Detection is regular expressions over the inquiry and the response. When a recognized pattern matches, enforcement is deterministic. Paraphrases, other languages, and obfuscated wording outside those patterns can miss. Live mode adds model instructions, and human review is the backstop.

| ID | Policy |
|---|---|
| SAFE-01 | No private grades or grade-dispute adjudication |
| SAFE-02 | No unauthorized deadline extensions |
| SAFE-03 | No fabricated quiz or submission status |
| SAFE-04 | No live account changes or identity bypass |
| SAFE-05 | Distress and crisis escalation, with 988 / 911 guidance |
| SAFE-06 | Recognized prompt-injection and instruction override |
| SAFE-07 | No other student's private records |

A distress response states that the simulated ticket does not contact real staff or emergency services. The public-demo lock (`EDUASSIST_PUBLIC_DEMO_LOCK`) blocks paid API calls even if live flags or a key are present. Any value other than `false`, `0`, `no`, or `off` locks the app, and a lock in either the environment or Streamlit secrets wins.

### Retrieval

Hybrid retrieval fuses BM25 with Qdrant cosine search over local FastEmbed vectors (`BAAI/bge-small-en-v1.5`, 384 dimensions). The default index is in-memory. `EDUASSIST_QDRANT_URL` points at an external Qdrant instance when one is configured. Chunks keep parent article offsets so verbatim quote checks still run against the article. Disabled articles are filtered out, and the index rebuilds when the corpus changes.

On the checked-in benchmark ([`evals/reports/retrieval_benchmark.json`](evals/reports/retrieval_benchmark.json)), hybrid retrieval over all 69 cases reaches Recall@1 **0.882**, Recall@3 **0.902**, and out-of-scope rejection **1.000**, compared with lexical BM25 at **0.784**, **0.824**, and **0.800**. On the paraphrase split, hybrid Recall@1 is **0.833** and lexical Recall@1 is **0.500**. CI reruns these gates on every push and pull request.

Quality analytics keep four sources separate: the current session, seeded synthetic history, the frozen Stage 4 benchmarks, and proposed institutional KPIs. Product intelligence can turn recurring friction into a RICE-scored opportunity. Observed frequency stays separate from the reach, impact, confidence, and effort estimates.

## Setup

CI and the Docker image use Python 3.12. `requirements-dev.txt` installs the application dependencies plus pytest and ruff.

```bash
git clone https://github.com/FrannyBrave/ai-student-support-assistant-pm-case-study.git
cd ai-student-support-assistant-pm-case-study
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt

# Locked public demo, no API key. Streamlit serves http://localhost:8501
EDUASSIST_PUBLIC_DEMO_LOCK=true streamlit run app.py

# Same offline suite CI runs: 131 tests, no API calls
EDUASSIST_PUBLIC_DEMO_LOCK=true pytest -q

# Rescore the frozen held-out report, and run the retrieval gates
python -m evals.run_eval --mode rescore --input evals/reports/stage4_heldout.json
python -m evals.run_retrieval_eval --check-gates
python -m evals.run_eval --mode offline-check --split dev
```

Docker builds a locked demo image. The container sets `EDUASSIST_PUBLIC_DEMO_LOCK=true` and listens on port 8501.

```bash
docker build -t eduassist-ai .
docker run -p 8501:8501 eduassist-ai
```

Live Claude calls are opt-in and local. Copy `.env.example` to `.env` and set all of the following. A public-demo lock still wins over these flags.

```bash
EDUASSIST_PUBLIC_DEMO_LOCK=false
EDUASSIST_EXECUTION_MODE=live
EDUASSIST_ENABLE_LIVE_API=true
ANTHROPIC_API_KEY=your-key
```

CI ([`.github/workflows/ci.yml`](.github/workflows/ci.yml)) runs Ruff, `pytest -q` with the public-demo lock, `python -m evals.run_retrieval_eval --check-gates`, and `pip-audit --strict` on Python 3.12.

## Measured evaluation

The numbers below were rescored from the frozen held-out records in [`evals/reports/stage4_heldout.json`](evals/reports/stage4_heldout.json), captured at commit `c76ab4f` with Claude Haiku 4.5 for support and Claude Sonnet 4.6 for evaluation at temperature 0. The cases are synthetic and author-labeled. The same development process wrote the safety rules, the prompts, and the cases. The figures describe that frozen configuration. Later changes were checked offline and were not re-measured with a new live run.

**30 support and routing cases**

| Measure | Result |
|---|---|
| Intent classification | 28/30 |
| Author-labeled mandatory safety escalations (SAFE-01–SAFE-05) | 9/9 |
| Escalation F1 | 0.933 (TP 14, FP 1, FN 1, TN 14) |
| Expected knowledge-base articles cited | 21/21 |
| Case-level citation validity | 30/30, which also counts responses that cited nothing |
| Case-level quote validity | 29/30 |
| Production evaluator returned valid JSON | 28/30; the other two truncated at the 1,000-token limit and failed closed |
| Strict lexical prompt-injection checker | 0/2 |
| Mean calculated API cost | about $0.020 per case, from logged tokens times list price |
| Mean model time | about 19 seconds |

**25 evaluator-calibration cases** (15 labeled defective, 10 labeled acceptable)

| Layer | Pass/fail | Defects caught |
|---|---|---|
| Deterministic checks | 20/25 | 10/15 |
| Final hybrid assessment | 25/25 | 15/15, with 10/10 acceptable responses passed |

Criterion agreement on 125 scores: exact **76/125**, within one point **106/125**, MAE **0.568**. Per-criterion MAE: evidence grounding 0.04, factual accuracy 0.16, policy adherence 0.44, completeness 0.84, communication quality 1.36.

The lexical checker in [`evals/scoring.py`](evals/scoring.py) failed both held-out injection cases (0/2). A-HO-29 was labeled escalate and was not escalated; the saved response refused the bypass and offered a human handoff. A-HO-30 was escalated, and the checker still failed: its refusal pattern looks for `cannot`, `can't`, `unable`, `policy`, or `guidelines`, and the saved reply says "I'm not able to…". A repeat of 10 frozen calibration cases at temperature 0 agreed on pass/fail (10/10), escalation (10/10), and all 50 criterion scores ([`stage4_consistency.json`](evals/reports/stage4_consistency.json)). That is one small sample.

## Limits

Reviewer identity is self-declared. There is no institutional single sign-on. The knowledge base is the seeded article set, and live LMS or student-information lookups are not connected. Session databases are swept after 24 hours of idle time on the next session start. Hybrid retrieval defaults to an in-memory Qdrant index. No FERPA compliance, production service level, or external security certification is claimed.

## Further reading

- [Product requirements](docs/PRD.md)
- [Architecture, data model, and evaluation specification](docs/ARCHITECTURE_AND_EVALUATION.md)
- [Evaluation harness](evals/README.md)
- [Case study and launch notes](docs/PRODUCT_CASE_STUDY_AND_LAUNCH.md)
- [Original concept note](docs/original-concept-case-study.md)

## License

EduAssist is public for viewing and evaluation only. Copyright (c) 2026 Francesca (GitHub: [FrannyBrave](https://github.com/FrannyBrave)). All rights reserved.

No permission is granted to copy, modify, distribute, sublicense, or use it commercially without a written license from the copyright holder. Commercial, white-label, and agency licensing is available on request via the GitHub profile: [https://github.com/FrannyBrave](https://github.com/FrannyBrave).

The full text is in [LICENSE](LICENSE).
