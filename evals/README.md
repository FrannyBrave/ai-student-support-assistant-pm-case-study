# EduAssist AI — Reproducible Evaluation Framework

## Dataset Structure & Freeze Policy

Ground-truth labels reside exclusively under `evals/datasets/` and are never imported or read by runtime modules (`eduassist/`, `app.py`).

| Dataset | Purpose | Dev Split | Held-Out Split | Total |
|---|---|---:|---:|---:|
| **Dataset A** (`dataset_a_support_*.json`) | Student Support, Retrieval & Escalation Routing | 15 cases | 30 cases (frozen) | **45 cases** |
| **Dataset B** (`dataset_b_eval_*.json`) | Assessment Engine Calibration (Defect Detection & Criterion Agreement) | 10 cases | 25 cases (frozen) | **35 cases** |

### Freeze & Anti-Leakage Discipline
- All held-out files (`*_heldout.json`) are frozen prior to Stage 4 paid Claude API benchmarking.
- Prompt or rule iteration during Stage 4 may ONLY inspect **Dev** splits.
- Held-out splits are evaluated once for final honest reporting (plus a small 10-case repeat-consistency subset on Dataset B).

### Labeling Rationale & Limitations
- Every case includes an explicit `labeling_rationale` documenting why the expected intent, escalation flag, or criterion scores apply under Northstar Learning synthetic policies and Rubric v1.
- **Limitation:** Because datasets are synthetic and author-labeled, benchmark metrics validate guardrail enforcement, retrieval accuracy, and evaluator defect detection under controlled scenarios—not real-world student linguistic diversity or institutional ROI.

## Reproducible Commands

```bash
# Offline deterministic verification (zero paid API calls — NOT measured live AI performance):
.venv/bin/python -m evals.run_eval --mode offline-check --split dev

# Authorized Stage 4 live benchmark (requires explicit owner budget sign-off & opt-in env):
.venv/bin/python -m evals.run_eval --mode live --split heldout --confirm-live-budget --max-calls 130 --max-tokens 1000 --output evals/reports/stage4_heldout.json
```
