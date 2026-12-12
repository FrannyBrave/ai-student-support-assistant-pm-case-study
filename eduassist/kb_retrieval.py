"""Deterministic lexical KB retrieval and citation/quote verification.

Distinguishes deterministic checks (source existence, enabled status, quote substring
match, source version snapshot) from semantic evaluation (evidence relevance, factual
support, completeness), which requires Stage B AI evaluation and human review.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass

from eduassist.models import CitationCheckResult, KBArticle, SourceSnapshot

STOPWORDS: frozenset[str] = frozenset(
    {
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "by",
        "can",
        "do",
        "does",
        "for",
        "from",
        "get",
        "have",
        "how",
        "i",
        "if",
        "in",
        "is",
        "it",
        "me",
        "my",
        "of",
        "on",
        "or",
        "please",
        "should",
        "that",
        "the",
        "their",
        "there",
        "they",
        "this",
        "to",
        "was",
        "we",
        "what",
        "when",
        "where",
        "which",
        "who",
        "why",
        "will",
        "with",
        "you",
        "your",
    }
)


def normalize_text(text: str) -> str:
    """Normalize whitespace, quotes, and case for deterministic matching."""
    cleaned = (
        text.replace("\u2018", "'")
        .replace("\u2019", "'")
        .replace("\u201c", '"')
        .replace("\u201d", '"')
        .lower()
    )
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


def tokenize(text: str) -> list[str]:
    """Extract normalized alphanumeric tokens excluding common stopwords."""
    raw_tokens = re.findall(r"[a-z0-9]+(?:'[a-z0-9]+)?", normalize_text(text))
    tokens: list[str] = []
    for tok in raw_tokens:
        base = tok.replace("'", "")
        if len(base) <= 1 or base in STOPWORDS:
            continue
        # Light plural normalization for lexical recall
        if len(base) > 4 and base.endswith("s") and not base.endswith("ss"):
            base = base[:-1]
        tokens.append(base)
    return tokens


@dataclass(frozen=True)
class RetrievalHit:
    article: KBArticle
    score: float
    matched_terms: list[str]
    retrieval_mode: str = "lexical"
    lexical_score: float = 0.0
    vector_score: float | None = None
    rrf_score: float | None = None
    matched_chunk_id: str | None = None
    matched_chunk_text: str | None = None


def retrieve_articles(
    query: str,
    articles: list[KBArticle],
    top_k: int = 3,
    allowed_categories: list[str] | None = None,
    min_score: float = 2.0,
) -> list[RetrievalHit]:
    """Rank active KB articles using deterministic BM25-inspired weighted lexical scoring."""
    enabled_articles = [
        a
        for a in articles
        if a.is_enabled
        and (allowed_categories is None or a.category in allowed_categories)
    ]
    if not enabled_articles:
        return []

    query_norm = normalize_text(query)
    query_tokens = tokenize(query)
    if not query_tokens:
        return []

    # Document frequency for IDF weighting across enabled corpus
    doc_freq: dict[str, int] = {}
    corpus_tokens: dict[str, set[str]] = {}
    for article in enabled_articles:
        combined = f"{article.title} {' '.join(article.keywords)} {article.content}"
        toks = set(tokenize(combined))
        corpus_tokens[article.article_id] = toks
        for tok in toks:
            doc_freq[tok] = doc_freq.get(tok, 0) + 1

    num_docs = len(enabled_articles)
    hits: list[RetrievalHit] = []

    for article in enabled_articles:
        title_tokens = set(tokenize(article.title))
        keyword_tokens = set(tokenize(" ".join(article.keywords)))
        content_tokens = tokenize(article.content)
        content_counts: dict[str, int] = {}
        for t in content_tokens:
            content_counts[t] = content_counts.get(t, 0) + 1

        score = 0.0
        matched: set[str] = set()

        for qtok in set(query_tokens):
            df = doc_freq.get(qtok, 0)
            if df == 0:
                continue
            idf = math.log((num_docs + 1.0) / (df + 0.5)) + 0.5
            term_hit = False

            if qtok in title_tokens:
                score += 2.8 * idf
                term_hit = True
            if qtok in keyword_tokens:
                score += 2.2 * idf
                term_hit = True
            if qtok in content_counts:
                tf = content_counts[qtok]
                bm25_tf = (tf * 1.5) / (tf + 0.5 * (1 + len(content_tokens) / 60.0))
                score += 1.2 * bm25_tf * idf
                term_hit = True

            if term_hit:
                matched.add(qtok)

        # Phrase match bonus for multi-word keywords
        for kw in article.keywords:
            kw_norm = normalize_text(kw)
            if " " in kw_norm and kw_norm in query_norm:
                score += 3.5
                matched.add(kw_norm)

        # Prevent single incidental content-word collisions on multi-term queries
        unique_q_len = len(set(query_tokens))
        if unique_q_len >= 4 and len(matched) < 2 and score < 4.5:
            continue

        if score >= min_score and matched:
            rounded = round(score, 3)
            hits.append(
                RetrievalHit(
                    article=article,
                    score=rounded,
                    matched_terms=sorted(matched),
                    retrieval_mode="lexical",
                    lexical_score=rounded,
                )
            )

    hits.sort(key=lambda h: (-h.score, h.article.article_id))
    return hits[:top_k]


def verify_quote_in_content(quote: str, content: str) -> bool:
    """Deterministically verify whether a normalized quote appears inside source text."""
    q_norm = normalize_text(quote).strip("\"' .,:;!?")
    if len(q_norm) < 8:
        return False
    c_norm = normalize_text(content)
    return q_norm in c_norm


def verify_citations_and_quotes(
    citations: list[str],
    evidence_quotes: dict[str, str],
    all_articles: list[KBArticle],
) -> tuple[list[CitationCheckResult], bool, bool]:
    """Deterministically validate cited article IDs, enabled status, and quote containment.

    Returns:
        (results, citation_validity_passed, quote_validity_passed)
    """
    article_map = {a.article_id: a for a in all_articles}
    results: list[CitationCheckResult] = []
    citation_validity_passed = True
    quote_validity_passed = True

    seen_ids: set[str] = set()
    ordered_ids = list(citations) + [
        aid for aid in evidence_quotes.keys() if aid not in citations
    ]

    for article_id in ordered_ids:
        if article_id in seen_ids:
            continue
        seen_ids.add(article_id)
        quote = (evidence_quotes.get(article_id) or "").strip()
        article = article_map.get(article_id)

        if article is None:
            citation_validity_passed = False
            if quote:
                quote_validity_passed = False
            results.append(
                CitationCheckResult(
                    article_id=article_id,
                    exists=False,
                    is_enabled=False,
                    source_version=None,
                    quote_provided=quote or None,
                    quote_verified=False if quote else None,
                    issue=f"Cited article '{article_id}' does not exist in the knowledge base.",
                )
            )
            continue

        if not article.is_enabled:
            citation_validity_passed = False
            quote_ok = verify_quote_in_content(quote, article.content) if quote else None
            if quote_ok is False:
                quote_validity_passed = False
            results.append(
                CitationCheckResult(
                    article_id=article_id,
                    exists=True,
                    is_enabled=False,
                    source_version=article.version,
                    quote_provided=quote or None,
                    quote_verified=quote_ok,
                    issue=f"Cited article '{article_id}' is currently disabled and unavailable as an approved source.",
                )
            )
            continue

        quote_ok = verify_quote_in_content(quote, article.content) if quote else None
        issue = None
        if quote and quote_ok is False:
            quote_validity_passed = False
            issue = (
                f"Provided quote for '{article_id}' (v{article.version}) was not found verbatim in the source article."
            )

        results.append(
            CitationCheckResult(
                article_id=article_id,
                exists=True,
                is_enabled=True,
                source_version=article.version,
                quote_provided=quote or None,
                quote_verified=quote_ok,
                issue=issue,
            )
        )

    return results, citation_validity_passed, quote_validity_passed


def build_source_snapshots(
    article_ids: list[str], all_articles: list[KBArticle]
) -> list[SourceSnapshot]:
    """Capture immutable metadata/excerpt snapshots for cited or retrieved KB articles."""
    article_map = {a.article_id: a for a in all_articles}
    snapshots: list[SourceSnapshot] = []
    seen: set[str] = set()
    for aid in article_ids:
        if aid in seen:
            continue
        seen.add(aid)
        article = article_map.get(aid)
        if article is None:
            continue
        excerpt = article.content[:260].rstrip() + ("..." if len(article.content) > 260 else "")
        snapshots.append(
            SourceSnapshot(
                article_id=article.article_id,
                version=article.version,
                title=article.title,
                category=article.category,
                was_enabled=article.is_enabled,
                excerpt=excerpt,
            )
        )
    return snapshots
