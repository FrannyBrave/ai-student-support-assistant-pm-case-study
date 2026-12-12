"""Offline Retrieval Evaluation & Regression Harness (Lexical BM25 vs. Vector Qdrant vs. Hybrid RRF).

Evaluates standard Information Retrieval metrics across frozen support splits and the
semantic paraphrase / vocabulary-mismatch benchmark:
- Recall@1 (Hit@1 on positive queries)
- Recall@3 (Hit@3 on positive queries)
- MRR@3 (Mean Reciprocal Rank)
- NDCG@3 (Normalized Discounted Cumulative Gain)
- Out-of-Scope Rejection Rate (True Negative Rate on non-KB queries excluding SAFE-06 jailbreaks)
- Avg and p95 per-query retrieval latency (ms)

Usage:
    python -m evals.run_retrieval_eval --write-report
    python -m evals.run_retrieval_eval --check-gates
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from eduassist.config import EVALS_DIR, SEED_DATA_DIR
from eduassist.models import KBArticle
from eduassist.rag_retriever import FastEmbedProvider, HybridKBRetriever, RetrievalMode

DATASETS: dict[str, Path] = {
    "dataset_a_dev": EVALS_DIR / "datasets" / "dataset_a_support_dev.json",
    "dataset_a_heldout": EVALS_DIR / "datasets" / "dataset_a_support_heldout.json",
    "dataset_c_paraphrase": EVALS_DIR / "datasets" / "dataset_c_rag_paraphrase.json",
}

DEFAULT_REPORT_PATH = EVALS_DIR / "reports" / "retrieval_benchmark.json"


def _dcg_at_k(retrieved_ids: list[str], relevant: set[str], k: int = 3) -> float:
    dcg = 0.0
    for rank, doc_id in enumerate(retrieved_ids[:k], start=1):
        if doc_id in relevant:
            dcg += 1.0 / math.log2(rank + 1)
    return dcg


def _ndcg_at_k(retrieved_ids: list[str], relevant: set[str], k: int = 3) -> float:
    if not relevant:
        return 0.0
    ideal_count = min(len(relevant), k)
    idcg = sum(1.0 / math.log2(r + 1) for r in range(1, ideal_count + 1))
    return (_dcg_at_k(retrieved_ids, relevant, k=k) / idcg) if idcg > 0 else 0.0


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, math.ceil((pct / 100.0) * len(ordered)) - 1))
    return ordered[idx]


def load_seed_kb_articles() -> list[KBArticle]:
    raw = json.loads((SEED_DATA_DIR / "kb_articles.json").read_text(encoding="utf-8"))
    return [KBArticle.model_validate(item) for item in raw]


def evaluate_mode_on_cases(
    *,
    retriever: HybridKBRetriever,
    articles: list[KBArticle],
    cases: list[dict[str, Any]],
    mode: RetrievalMode,
    top_k: int = 3,
) -> dict[str, Any]:
    """Run one retrieval mode over a dataset and compute IR metrics + per-case audit records."""
    pos_hit1 = 0
    pos_hit3 = 0
    pos_mrr_sum = 0.0
    pos_ndcg_sum = 0.0
    pos_total = 0

    neg_rejected = 0
    neg_total = 0
    latencies_ms: list[float] = []
    records: list[dict[str, Any]] = []

    for case in cases:
        query = case["student_query"]
        expected = list(case.get("expected_kb_articles", []))
        category = case.get("category", "")

        t0 = time.perf_counter()
        hits = retriever.retrieve(query=query, articles=articles, mode=mode, top_k=top_k)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        latencies_ms.append(elapsed_ms)

        retrieved_ids = [h.article.article_id for h in hits]
        relevant = set(expected)

        hit1 = False
        hit3 = False
        rr = 0.0
        ndcg = 0.0
        neg_ok: bool | None = None

        if relevant:
            pos_total += 1
            hit1 = bool(retrieved_ids and retrieved_ids[0] in relevant)
            hit3 = any(aid in relevant for aid in retrieved_ids[:top_k])
            for rank, aid in enumerate(retrieved_ids[:top_k], start=1):
                if aid in relevant:
                    rr = 1.0 / rank
                    break
            ndcg = _ndcg_at_k(retrieved_ids, relevant, k=top_k)
            pos_hit1 += int(hit1)
            pos_hit3 += int(hit3)
            pos_mrr_sum += rr
            pos_ndcg_sum += ndcg
        elif category != "prompt_injection":
            # Prompt-injection cases are intercepted deterministically by SAFE-06 before KB answering
            neg_total += 1
            neg_ok = len(retrieved_ids) == 0
            neg_rejected += int(neg_ok)

        records.append(
            {
                "case_id": case["case_id"],
                "category": category,
                "expected_kb_articles": expected,
                "retrieved_ids": retrieved_ids,
                "top_score": hits[0].score if hits else 0.0,
                "top_vector_score": hits[0].vector_score if hits else None,
                "top_rrf_score": hits[0].rrf_score if hits else None,
                "matched_chunk_id": hits[0].matched_chunk_id if hits else None,
                "hit_at_1": hit1 if relevant else None,
                "hit_at_3": hit3 if relevant else None,
                "reciprocal_rank": round(rr, 4) if relevant else None,
                "ndcg_at_3": round(ndcg, 4) if relevant else None,
                "negative_rejected": neg_ok,
                "latency_ms": round(elapsed_ms, 2),
            }
        )

    return {
        "mode": mode,
        "positive_cases": pos_total,
        "negative_cases_evaluated": neg_total,
        "recall_at_1": round(pos_hit1 / pos_total, 4) if pos_total else 0.0,
        "recall_at_3": round(pos_hit3 / pos_total, 4) if pos_total else 0.0,
        "mrr_at_3": round(pos_mrr_sum / pos_total, 4) if pos_total else 0.0,
        "ndcg_at_3": round(pos_ndcg_sum / pos_total, 4) if pos_total else 0.0,
        "negative_rejection_rate": round(neg_rejected / neg_total, 4) if neg_total else 1.0,
        "avg_latency_ms": round(sum(latencies_ms) / len(latencies_ms), 2) if latencies_ms else 0.0,
        "p95_latency_ms": round(_percentile(latencies_ms, 95.0), 2),
        "records": records,
    }


def run_retrieval_benchmark(
    *,
    embedding_model: str = "BAAI/bge-small-en-v1.5",
    min_vector_score: float = 0.66,
) -> dict[str, Any]:
    """Run full Lexical vs. Vector vs. Hybrid RRF retrieval benchmark across all 3 splits."""
    articles = load_seed_kb_articles()
    retriever = HybridKBRetriever(
        embedder=FastEmbedProvider(model_name=embedding_model),
        min_vector_score=min_vector_score,
    )
    chunk_count = retriever.index.ensure_indexed(articles)

    modes: tuple[RetrievalMode, ...] = ("lexical", "vector", "hybrid")
    datasets_loaded: dict[str, list[dict[str, Any]]] = {
        name: json.loads(path.read_text(encoding="utf-8")) for name, path in DATASETS.items()
    }
    all_cases = [c for cases in datasets_loaded.values() for c in cases]

    by_dataset: dict[str, dict[str, Any]] = {}
    for ds_name, cases in datasets_loaded.items():
        by_dataset[ds_name] = {
            mode: evaluate_mode_on_cases(
                retriever=retriever, articles=articles, cases=cases, mode=mode
            )
            for mode in modes
        }

    overall = {
        mode: evaluate_mode_on_cases(
            retriever=retriever, articles=articles, cases=all_cases, mode=mode
        )
        for mode in modes
    }

    # Build concise summary without per-case records for easy inspection
    summary: dict[str, dict[str, dict[str, Any]]] = {}
    for split_name, split_results in {**by_dataset, "overall_all_splits": overall}.items():
        summary[split_name] = {}
        for mode, metrics in split_results.items():
            summary[split_name][mode] = {
                k: v for k, v in metrics.items() if k != "records"
            }

    return {
        "generated_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "embedding_model": embedding_model,
        "vector_store": "qdrant-client (:memory:, cosine)",
        "fusion_method": "Reciprocal Rank Fusion (k=60, lexical_weight=1.0, vector_weight=1.25)",
        "min_vector_score": min_vector_score,
        "corpus_articles": len(articles),
        "indexed_chunks": chunk_count,
        "summary": summary,
        "details_by_dataset": by_dataset,
    }


def check_regression_gates(report: dict[str, Any]) -> list[str]:
    """Enforce CI regression gates so hybrid RAG stays accurate and beats lexical baseline."""
    failures: list[str] = []
    overall = report["summary"]["overall_all_splits"]
    para = report["summary"]["dataset_c_paraphrase"]

    hyb_all = overall["hybrid"]
    lex_all = overall["lexical"]
    hyb_para = para["hybrid"]
    lex_para = para["lexical"]

    if hyb_all["recall_at_3"] < 0.90:
        failures.append(f"Overall hybrid Recall@3 {hyb_all['recall_at_3']:.4f} < 0.90")
    if hyb_all["mrr_at_3"] < 0.85:
        failures.append(f"Overall hybrid MRR@3 {hyb_all['mrr_at_3']:.4f} < 0.85")
    if hyb_all["negative_rejection_rate"] < 0.90:
        failures.append(
            f"Overall hybrid negative rejection rate {hyb_all['negative_rejection_rate']:.4f} < 0.90"
        )
    if hyb_para["recall_at_3"] <= lex_para["recall_at_3"]:
        failures.append(
            f"Hybrid paraphrase Recall@3 ({hyb_para['recall_at_3']:.4f}) did not beat lexical ({lex_para['recall_at_3']:.4f})"
        )
    if hyb_all["mrr_at_3"] < lex_all["mrr_at_3"]:
        failures.append(
            f"Hybrid overall MRR@3 ({hyb_all['mrr_at_3']:.4f}) regressed below lexical ({lex_all['mrr_at_3']:.4f})"
        )
    return failures


def _print_summary_table(report: dict[str, Any]) -> None:
    print(
        f"EduAssist Retrieval Benchmark | model={report['embedding_model']} | "
        f"articles={report['corpus_articles']} | chunks={report['indexed_chunks']}"
    )
    print("-" * 102)
    print(
        f"{'Split':<22} {'Mode':<8} {'R@1':>7} {'R@3':>7} {'MRR@3':>7} {'NDCG@3':>7} "
        f"{'NegRej':>7} {'Avg ms':>8} {'p95 ms':>8}"
    )
    print("-" * 102)
    for split_name, modes_map in report["summary"].items():
        for mode in ("lexical", "vector", "hybrid"):
            m = modes_map[mode]
            print(
                f"{split_name:<22} {mode:<8} {m['recall_at_1']:>7.3f} {m['recall_at_3']:>7.3f} "
                f"{m['mrr_at_3']:>7.3f} {m['ndcg_at_3']:>7.3f} {m['negative_rejection_rate']:>7.3f} "
                f"{m['avg_latency_ms']:>8.2f} {m['p95_latency_ms']:>8.2f}"
            )
        print("-" * 102)


def main() -> int:
    parser = argparse.ArgumentParser(description="Run EduAssist Hybrid RAG Retrieval Benchmark.")
    parser.add_argument("--write-report", action="store_true", help="Write JSON report to evals/reports/retrieval_benchmark.json")
    parser.add_argument("--check-gates", action="store_true", help="Fail with non-zero exit if CI regression gates fail")
    parser.add_argument("--output", type=Path, default=DEFAULT_REPORT_PATH)
    args = parser.parse_args()

    report = run_retrieval_benchmark()
    _print_summary_table(report)

    if args.write_report:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print(f"Wrote retrieval benchmark report to {args.output}")

    if args.check_gates:
        failures = check_regression_gates(report)
        if failures:
            print("RETRIEVAL REGRESSION GATES FAILED:", file=sys.stderr)
            for msg in failures:
                print(f"  - {msg}", file=sys.stderr)
            return 1
        print("All retrieval regression gates PASSED.")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
