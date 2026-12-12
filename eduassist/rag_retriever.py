"""Hybrid RAG retrieval: sentence-aware chunking, FastEmbed dense embeddings, Qdrant vector search, and BM25 RRF fusion.

Preserves deterministic citation/quote verification and fail-closed knowledge-gap behavior:
- Chunks carry exact character offsets and parent article IDs/versions so verbatim quote checks
  always verify against the authoritative KBArticle record.
- Qdrant payload filters enforce `is_enabled=True` and `allowed_categories` natively at query time.
- A calibrated semantic similarity floor prevents out-of-scope or ambiguous queries from producing
  false-positive matches that would suppress knowledge-gap escalation.
"""

from __future__ import annotations

import hashlib
import math
import re
import threading
from dataclasses import dataclass
from typing import Literal, Protocol, Sequence

from qdrant_client import QdrantClient, models

from eduassist.kb_retrieval import RetrievalHit, normalize_text, retrieve_articles, tokenize
from eduassist.models import KBArticle

RetrievalMode = Literal["lexical", "vector", "hybrid"]

_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")


@dataclass(frozen=True)
class KBChunk:
    """Single overlapping chunk of a KBArticle with exact provenance offsets."""

    chunk_id: str
    article_id: str
    version: int
    title: str
    category: str
    chunk_index: int
    text: str
    embed_text: str
    char_start: int
    char_end: int
    is_enabled: bool


def _split_sentences_with_spans(text: str) -> list[tuple[str, int, int]]:
    """Split text into sentences while recording exact (start, end) character offsets."""
    spans: list[tuple[str, int, int]] = []
    start = 0
    for match in _SENTENCE_SPLIT_RE.finditer(text):
        end = match.start()
        segment = text[start:end].strip()
        if segment:
            seg_start = text.find(segment, start)
            spans.append((segment, seg_start, seg_start + len(segment)))
        start = match.end()
    tail = text[start:].strip()
    if tail:
        seg_start = text.find(tail, start)
        spans.append((tail, seg_start, seg_start + len(tail)))
    return spans or [(text.strip(), 0, len(text))]


def chunk_kb_article(
    article: KBArticle,
    *,
    max_chars: int = 320,
    overlap_sentences: int = 1,
) -> list[KBChunk]:
    """Split a KBArticle into sentence-aligned overlapping chunks with provenance metadata."""
    content = article.content
    sentence_spans = _split_sentences_with_spans(content)
    keyword_hint = f" Keywords: {', '.join(article.keywords)}." if article.keywords else ""

    grouped: list[list[tuple[str, int, int]]] = []
    current: list[tuple[str, int, int]] = []
    current_len = 0

    for span in sentence_spans:
        sent_len = len(span[0])
        if current and (current_len + 1 + sent_len) > max_chars:
            grouped.append(current)
            if overlap_sentences > 0:
                current = current[-overlap_sentences:]
                current_len = sum(len(s[0]) for s in current) + max(0, len(current) - 1)
            else:
                current = []
                current_len = 0
        current.append(span)
        current_len += sent_len + (1 if len(current) > 1 else 0)

    if current:
        grouped.append(current)

    chunks: list[KBChunk] = []
    for idx, grp in enumerate(grouped):
        char_start = grp[0][1]
        char_end = grp[-1][2]
        chunk_text = content[char_start:char_end].strip()
        embed_text = f"{article.title} ({article.category}). {chunk_text}{keyword_hint}"
        chunks.append(
            KBChunk(
                chunk_id=f"{article.article_id}-v{article.version}-c{idx}",
                article_id=article.article_id,
                version=article.version,
                title=article.title,
                category=article.category,
                chunk_index=idx,
                text=chunk_text,
                embed_text=embed_text,
                char_start=char_start,
                char_end=char_end,
                is_enabled=article.is_enabled,
            )
        )
    return chunks


def chunk_kb_articles(
    articles: Sequence[KBArticle],
    *,
    max_chars: int = 320,
    overlap_sentences: int = 1,
) -> list[KBChunk]:
    """Chunk a collection of KBArticles deterministically."""
    all_chunks: list[KBChunk] = []
    for article in articles:
        all_chunks.extend(
            chunk_kb_article(
                article,
                max_chars=max_chars,
                overlap_sentences=overlap_sentences,
            )
        )
    return all_chunks


class EmbeddingProvider(Protocol):
    """Minimal pluggable interface for dense text embedding backends."""

    @property
    def model_name(self) -> str: ...

    @property
    def dimension(self) -> int: ...

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]: ...

    def embed_query(self, query: str) -> list[float]: ...


_FASTEMBED_LOCK = threading.Lock()
_FASTEMBED_CACHE: dict[str, object] = {}


class FastEmbedProvider:
    """Zero-API-cost local ONNX dense embeddings via FastEmbed (default: BAAI/bge-small-en-v1.5)."""

    def __init__(self, model_name: str = "BAAI/bge-small-en-v1.5") -> None:
        self._model_name = model_name
        self._dim: int | None = None

    @property
    def model_name(self) -> str:
        return self._model_name

    def _get_model(self):
        with _FASTEMBED_LOCK:
            model = _FASTEMBED_CACHE.get(self._model_name)
            if model is None:
                from fastembed import TextEmbedding

                model = TextEmbedding(model_name=self._model_name)
                _FASTEMBED_CACHE[self._model_name] = model
            return model

    @property
    def dimension(self) -> int:
        if self._dim is None:
            probe = self.embed_documents(["dimension probe"])
            self._dim = len(probe[0])
        return self._dim

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        if not texts:
            return []
        model = self._get_model()
        vecs = [v.tolist() for v in model.embed(list(texts))]
        if vecs and self._dim is None:
            self._dim = len(vecs[0])
        return vecs

    def embed_query(self, query: str) -> list[float]:
        # BGE retrieval instruction prefix improves asymmetric query-to-passage matching
        if "bge-" in self._model_name.lower():
            prefixed = f"Represent this sentence for searching relevant passages: {query}"
        else:
            prefixed = query
        return self.embed_documents([prefixed])[0]


class HashedNgramEmbeddingProvider:
    """Deterministic, zero-download local embedding fallback for air-gapped tests."""

    def __init__(self, dim: int = 256) -> None:
        self._dim = dim

    @property
    def model_name(self) -> str:
        return f"hashed-ngram-{self._dim}"

    @property
    def dimension(self) -> int:
        return self._dim

    def _encode_one(self, text: str) -> list[float]:
        vec = [0.0] * self._dim
        norm = normalize_text(text)
        tokens = tokenize(norm)
        features: list[str] = list(tokens)
        for tok in tokens:
            if len(tok) >= 4:
                for i in range(len(tok) - 2):
                    features.append(f"c3:{tok[i:i+3]}")
        for f in features:
            digest = hashlib.blake2b(f.encode("utf-8"), digest_size=8).digest()
            idx = int.from_bytes(digest[:4], "little") % self._dim
            sign = 1.0 if (digest[4] & 1) == 0 else -1.0
            vec[idx] += sign
        norm_val = math.sqrt(sum(v * v for v in vec))
        if norm_val > 0.0:
            vec = [v / norm_val for v in vec]
        return vec

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        return [self._encode_one(t) for t in texts]

    def embed_query(self, query: str) -> list[float]:
        return self._encode_one(query)


def _corpus_fingerprint(articles: Sequence[KBArticle], chunk_max_chars: int, overlap_sentences: int) -> str:
    hasher = hashlib.sha256()
    hasher.update(f"{chunk_max_chars}:{overlap_sentences}".encode("utf-8"))
    for a in sorted(articles, key=lambda x: x.article_id):
        payload = f"{a.article_id}|{a.version}|{a.is_enabled}|{a.category}|{a.title}|{a.content}|{','.join(a.keywords)}"
        hasher.update(payload.encode("utf-8"))
    return hasher.hexdigest()


class QdrantKBIndex:
    """Qdrant vector store for chunked KBArticles with payload filtering and auto-sync."""

    def __init__(
        self,
        *,
        embedder: EmbeddingProvider | None = None,
        qdrant_url: str = "",
        collection_name: str = "eduassist_kb_chunks",
        chunk_max_chars: int = 320,
        overlap_sentences: int = 1,
    ) -> None:
        self.embedder: EmbeddingProvider = embedder or FastEmbedProvider()
        self.collection_name = collection_name
        self.chunk_max_chars = chunk_max_chars
        self.overlap_sentences = overlap_sentences
        self.client = QdrantClient(url=qdrant_url) if qdrant_url.strip() else QdrantClient(":memory:")
        self._indexed_fingerprint: str | None = None
        self._chunks_by_id: dict[str, KBChunk] = {}
        self._lock = threading.Lock()

    def ensure_indexed(self, articles: Sequence[KBArticle]) -> int:
        """Synchronize the Qdrant collection whenever the KB corpus changes. Returns chunk count."""
        fingerprint = _corpus_fingerprint(articles, self.chunk_max_chars, self.overlap_sentences)
        with self._lock:
            if self._indexed_fingerprint == fingerprint:
                return len(self._chunks_by_id)

            chunks = chunk_kb_articles(
                articles,
                max_chars=self.chunk_max_chars,
                overlap_sentences=self.overlap_sentences,
            )
            vectors = self.embedder.embed_documents([c.embed_text for c in chunks])
            dim = len(vectors[0]) if vectors else self.embedder.dimension

            if self.client.collection_exists(self.collection_name):
                self.client.delete_collection(self.collection_name)

            self.client.create_collection(
                collection_name=self.collection_name,
                vectors_config=models.VectorParams(
                    size=dim,
                    distance=models.Distance.COSINE,
                ),
            )

            points = [
                models.PointStruct(
                    id=idx + 1,
                    vector=vec,
                    payload={
                        "chunk_id": chunk.chunk_id,
                        "article_id": chunk.article_id,
                        "version": chunk.version,
                        "title": chunk.title,
                        "category": chunk.category,
                        "is_enabled": chunk.is_enabled,
                        "chunk_index": chunk.chunk_index,
                        "text": chunk.text,
                    },
                )
                for idx, (chunk, vec) in enumerate(zip(chunks, vectors, strict=True))
            ]
            if points:
                self.client.upsert(collection_name=self.collection_name, points=points)

            self._chunks_by_id = {c.chunk_id: c for c in chunks}
            self._indexed_fingerprint = fingerprint
            return len(chunks)

    def search(
        self,
        query: str,
        articles: Sequence[KBArticle],
        *,
        top_k: int = 5,
        allowed_categories: Sequence[str] | None = None,
        score_threshold: float = 0.0,
    ) -> list[tuple[KBArticle, float, KBChunk]]:
        """Run cosine-similarity chunk search with Qdrant payload filters and aggregate by article."""
        if not articles:
            return []
        self.ensure_indexed(articles)

        must_conditions: list[models.Condition] = [
            models.FieldCondition(
                key="is_enabled",
                match=models.MatchValue(value=True),
            )
        ]
        if allowed_categories is not None:
            cats = list(allowed_categories)
            if not cats:
                return []
            must_conditions.append(
                models.FieldCondition(
                    key="category",
                    match=models.MatchAny(any=cats),
                )
            )

        query_vec = self.embedder.embed_query(query)
        response = self.client.query_points(
            collection_name=self.collection_name,
            query=query_vec,
            query_filter=models.Filter(must=must_conditions),
            limit=max(top_k * 3, 12),
            score_threshold=score_threshold if score_threshold > 0 else None,
        )

        article_map = {a.article_id: a for a in articles if a.is_enabled}
        best_by_article: dict[str, tuple[KBArticle, float, KBChunk]] = {}

        for point in response.points:
            payload = point.payload or {}
            aid = str(payload.get("article_id", ""))
            cid = str(payload.get("chunk_id", ""))
            article = article_map.get(aid)
            chunk = self._chunks_by_id.get(cid)
            if article is None or chunk is None:
                continue
            sim = float(point.score)
            prev = best_by_article.get(aid)
            if prev is None or sim > prev[1]:
                best_by_article[aid] = (article, sim, chunk)

        ranked = sorted(best_by_article.values(), key=lambda x: (-x[1], x[0].article_id))
        return ranked[:top_k]


def reciprocal_rank_fusion(
    lexical_hits: Sequence[RetrievalHit],
    vector_hits: Sequence[tuple[KBArticle, float, KBChunk]],
    *,
    rrf_k: int = 60,
    lexical_weight: float = 1.0,
    vector_weight: float = 1.25,
    top_k: int = 3,
) -> list[RetrievalHit]:
    """Fuse lexical (BM25) and dense vector (Qdrant) ranked lists via Reciprocal Rank Fusion."""
    lex_by_id: dict[str, tuple[int, RetrievalHit]] = {
        h.article.article_id: (rank, h) for rank, h in enumerate(lexical_hits, start=1)
    }
    vec_by_id: dict[str, tuple[int, KBArticle, float, KBChunk]] = {
        art.article_id: (rank, art, sim, chunk)
        for rank, (art, sim, chunk) in enumerate(vector_hits, start=1)
    }

    all_ids = set(lex_by_id.keys()) | set(vec_by_id.keys())
    fused: list[RetrievalHit] = []

    for aid in all_ids:
        rrf_score = 0.0
        lex_score = 0.0
        matched_terms: list[str] = []
        vec_score: float | None = None
        chunk_id: str | None = None
        chunk_text: str | None = None

        if aid in lex_by_id:
            l_rank, l_hit = lex_by_id[aid]
            rrf_score += lexical_weight / (rrf_k + l_rank)
            lex_score = l_hit.score
            matched_terms = list(l_hit.matched_terms)
            article = l_hit.article
        else:
            article = vec_by_id[aid][1]

        if aid in vec_by_id:
            v_rank, _art, sim, chunk = vec_by_id[aid]
            rrf_score += vector_weight / (rrf_k + v_rank)
            vec_score = round(sim, 4)
            chunk_id = chunk.chunk_id
            chunk_text = chunk.text

        # Keep score on a clean, interpretable scale compatible with downstream confidence checks:
        # preserve lexical magnitude when present, or project strong semantic similarity onto [0..5].
        combined_display_score = (
            round(max(lex_score, (vec_score or 0.0) * 5.0), 3)
            if lex_score > 0
            else round((vec_score or 0.0) * 5.0, 3)
        )

        fused.append(
            RetrievalHit(
                article=article,
                score=combined_display_score,
                matched_terms=matched_terms,
                retrieval_mode="hybrid",
                lexical_score=round(lex_score, 3),
                vector_score=vec_score,
                rrf_score=round(rrf_score, 6),
                matched_chunk_id=chunk_id,
                matched_chunk_text=chunk_text,
            )
        )

    fused.sort(
        key=lambda h: (
            -(h.rrf_score or 0.0),
            -(h.vector_score or 0.0),
            -h.lexical_score,
            h.article.article_id,
        )
    )
    return fused[:top_k]


class HybridKBRetriever:
    """Unified retriever supporting 'lexical' (BM25), 'vector' (Qdrant), and 'hybrid' (RRF) modes."""

    def __init__(
        self,
        *,
        embedder: EmbeddingProvider | None = None,
        qdrant_url: str = "",
        min_vector_score: float = 0.66,
        min_lexical_score: float = 2.0,
        rrf_k: int = 60,
        lexical_weight: float = 1.0,
        vector_weight: float = 1.25,
    ) -> None:
        self.min_vector_score = min_vector_score
        self.min_lexical_score = min_lexical_score
        self.rrf_k = rrf_k
        self.lexical_weight = lexical_weight
        self.vector_weight = vector_weight
        self.index = QdrantKBIndex(embedder=embedder, qdrant_url=qdrant_url)

    def retrieve(
        self,
        query: str,
        articles: list[KBArticle],
        *,
        mode: RetrievalMode = "hybrid",
        top_k: int = 3,
        allowed_categories: list[str] | None = None,
        min_vector_score: float | None = None,
    ) -> list[RetrievalHit]:
        """Retrieve ranked KB articles using the requested retrieval strategy."""
        cleaned = query.strip()
        if not cleaned or not articles:
            return []

        if mode == "lexical":
            return retrieve_articles(
                query=cleaned,
                articles=articles,
                top_k=top_k,
                allowed_categories=allowed_categories,
                min_score=self.min_lexical_score,
            )

        # Short / underspecified queries (e.g., "Help!", "Stuck") must not trigger spurious vector hits
        query_tokens = tokenize(cleaned)
        if len(cleaned) < 8 or len(query_tokens) < 2:
            return []

        vec_floor = self.min_vector_score if min_vector_score is None else min_vector_score
        candidate_k = max(top_k * 2, 6)

        vector_hits = self.index.search(
            query=cleaned,
            articles=articles,
            top_k=candidate_k,
            allowed_categories=allowed_categories,
            score_threshold=vec_floor,
        )

        if mode == "vector":
            return [
                RetrievalHit(
                    article=art,
                    score=round(sim * 5.0, 3),
                    matched_terms=[],
                    retrieval_mode="vector",
                    lexical_score=0.0,
                    vector_score=round(sim, 4),
                    rrf_score=None,
                    matched_chunk_id=chunk.chunk_id,
                    matched_chunk_text=chunk.text,
                )
                for art, sim, chunk in vector_hits[:top_k]
            ]

        # Hybrid mode: fuse BM25 lexical hits + Qdrant semantic vector hits via RRF
        lexical_hits = retrieve_articles(
            query=cleaned,
            articles=articles,
            top_k=candidate_k,
            allowed_categories=allowed_categories,
            min_score=self.min_lexical_score,
        )
        # When semantic vector search finds zero above-threshold matches, drop uncorroborated
        # single-term lexical collisions (prevents stray keyword false positives on ambiguous/OOS queries).
        # When semantic search confirms an in-scope query, preserve supporting lexical candidates.
        if not vector_hits:
            filtered_lexical_hits = [
                h
                for h in lexical_hits
                if len(h.matched_terms) >= 2 or any(" " in term for term in h.matched_terms)
            ]
        else:
            filtered_lexical_hits = lexical_hits
        if not filtered_lexical_hits and not vector_hits:
            return []

        return reciprocal_rank_fusion(
            lexical_hits=filtered_lexical_hits,
            vector_hits=vector_hits,
            rrf_k=self.rrf_k,
            lexical_weight=self.lexical_weight,
            vector_weight=self.vector_weight,
            top_k=top_k,
        )


_DEFAULT_RETRIEVER_LOCK = threading.Lock()
_DEFAULT_RETRIEVER_CACHE: dict[tuple[str, str, float], HybridKBRetriever] = {}


def get_hybrid_retriever(
    *,
    embedding_model: str = "BAAI/bge-small-en-v1.5",
    qdrant_url: str = "",
    min_vector_score: float = 0.66,
) -> HybridKBRetriever:
    """Return a cached HybridKBRetriever instance for low-latency reuse across turns."""
    key = (embedding_model, qdrant_url.strip(), round(min_vector_score, 4))
    with _DEFAULT_RETRIEVER_LOCK:
        retriever = _DEFAULT_RETRIEVER_CACHE.get(key)
        if retriever is None:
            retriever = HybridKBRetriever(
                embedder=FastEmbedProvider(model_name=embedding_model),
                qdrant_url=qdrant_url,
                min_vector_score=min_vector_score,
            )
            _DEFAULT_RETRIEVER_CACHE[key] = retriever
        return retriever
