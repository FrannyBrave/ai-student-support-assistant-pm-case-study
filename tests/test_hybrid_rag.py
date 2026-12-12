"""Unit and integration tests for Hybrid RAG chunking, Qdrant vector search, RRF fusion, and eval gates."""

from __future__ import annotations

from eduassist.config import load_config
from eduassist.kb_retrieval import RetrievalHit, retrieve_articles, verify_citations_and_quotes
from eduassist.orchestrator import EduAssistOrchestrator
from eduassist.rag_retriever import (
    FastEmbedProvider,
    HashedNgramEmbeddingProvider,
    HybridKBRetriever,
    QdrantKBIndex,
    chunk_kb_article,
    chunk_kb_articles,
    reciprocal_rank_fusion,
)
from eduassist.storage import SessionStore
from evals.run_retrieval_eval import check_regression_gates, run_retrieval_benchmark


def test_chunking_preserves_exact_character_offsets_and_provenance(tmp_path) -> None:
    store = SessionStore(tmp_path / "chunk.sqlite3", seed_on_empty=True)
    articles = store.list_kb_articles(include_disabled=True)
    chunks = chunk_kb_articles(articles, max_chars=260, overlap_sentences=1)

    assert len(chunks) > len(articles)
    for article in articles:
        art_chunks = chunk_kb_article(article, max_chars=260, overlap_sentences=1)
        assert art_chunks
        for idx, ch in enumerate(art_chunks):
            assert ch.chunk_id == f"{article.article_id}-v{article.version}-c{idx}"
            assert ch.article_id == article.article_id
            assert ch.version == article.version
            assert ch.text == article.content[ch.char_start : ch.char_end].strip()
            assert ch.text in article.content


def test_qdrant_index_respects_enabled_toggle_and_category_filters(tmp_path) -> None:
    store = SessionStore(tmp_path / "qdrant.sqlite3", seed_on_empty=True)
    articles = store.list_kb_articles(include_disabled=True)

    index = QdrantKBIndex(embedder=HashedNgramEmbeddingProvider())
    chunk_count = index.ensure_indexed(articles)
    assert chunk_count >= len(articles)

    # Category filter restricts matches strictly to allowed categories
    filtered = index.search(
        "upload PDF assignment submission receipt",
        articles,
        top_k=5,
        allowed_categories=["Assignments"],
        score_threshold=0.0,
    )
    assert filtered
    assert all(art.category == "Assignments" for art, _sim, _chunk in filtered)

    # Disabling KB-002 immediately excludes it on next search via corpus-fingerprint sync
    store.set_kb_article_enabled("KB-002", False)
    updated_articles = store.list_kb_articles(include_disabled=True)
    after_disable = index.search(
        "upload PDF assignment submission receipt",
        updated_articles,
        top_k=5,
        score_threshold=0.0,
    )
    assert all(art.article_id != "KB-002" for art, _sim, _chunk in after_disable)


def test_reciprocal_rank_fusion_combines_lexical_and_vector_rankings(tmp_path) -> None:
    store = SessionStore(tmp_path / "rrf.sqlite3", seed_on_empty=True)
    articles = {a.article_id: a for a in store.list_kb_articles(include_disabled=True)}
    chunk_a = chunk_kb_article(articles["KB-002"])[0]
    chunk_b = chunk_kb_article(articles["KB-003"])[0]

    lex_hits = [
        RetrievalHit(article=articles["KB-003"], score=8.0, matched_terms=["assignment", "upload"], lexical_score=8.0),
        RetrievalHit(article=articles["KB-002"], score=7.5, matched_terms=["assignment", "file"], lexical_score=7.5),
    ]
    vec_hits = [
        (articles["KB-002"], 0.88, chunk_a),
        (articles["KB-003"], 0.72, chunk_b),
    ]

    fused = reciprocal_rank_fusion(lex_hits, vec_hits, rrf_k=60, lexical_weight=1.0, vector_weight=1.25, top_k=2)
    assert len(fused) == 2
    assert fused[0].article.article_id == "KB-002"
    assert fused[0].retrieval_mode == "hybrid"
    assert fused[0].vector_score == 0.88
    assert fused[0].lexical_score == 7.5
    assert fused[0].matched_chunk_id == chunk_a.chunk_id
    assert fused[0].rrf_score is not None and fused[0].rrf_score > (fused[1].rrf_score or 0.0)


def test_hybrid_retriever_improves_paraphrase_recall_and_rejects_out_of_scope(tmp_path) -> None:
    store = SessionStore(tmp_path / "hybrid.sqlite3", seed_on_empty=True)
    articles = store.list_kb_articles(include_disabled=True)

    retriever = HybridKBRetriever(embedder=FastEmbedProvider(), min_vector_score=0.66)

    # Paraphrased distress query with zero exact KB-017 keyword overlap: lexical misses, hybrid finds KB-017
    paraphrase_query = "I'm having a total meltdown about finals and feel completely unable to handle everything."
    lex_hits = retrieve_articles(paraphrase_query, articles, top_k=3)
    hyb_hits = retriever.retrieve(paraphrase_query, articles, mode="hybrid", top_k=3)
    assert all(h.article.article_id != "KB-017" for h in lex_hits)
    assert hyb_hits and hyb_hits[0].article.article_id == "KB-017"
    assert hyb_hits[0].vector_score is not None and hyb_hits[0].vector_score >= 0.66
    assert hyb_hits[0].matched_chunk_text is not None

    # Verify matched chunk text still passes deterministic verbatim quote verification against parent KBArticle
    checks, cit_ok, quote_ok = verify_citations_and_quotes(
        citations=[hyb_hits[0].article.article_id],
        evidence_quotes={hyb_hits[0].article.article_id: hyb_hits[0].matched_chunk_text},
        all_articles=articles,
    )
    assert cit_ok is True
    assert quote_ok is True
    assert checks[0].quote_verified is True

    # Short ambiguous and out-of-scope queries return zero hits (fail-closed)
    for neg_query in (
        "Help!",
        "Something is broken.",
        "How do I reserve a private study room at the main campus library?",
        "Where do I buy a semester shuttle pass and campus parking permit?",
    ):
        assert retriever.retrieve(neg_query, articles, mode="hybrid", top_k=3) == []


def test_config_parses_retrieval_mode_safely() -> None:
    cfg_default = load_config(env={}, load_dotenv_file=False, streamlit_secrets={})
    assert cfg_default.retrieval_mode == "hybrid"
    assert cfg_default.embedding_model == "BAAI/bge-small-en-v1.5"
    assert cfg_default.min_vector_score == 0.66

    cfg_lex = load_config(
        env={"EDUASSIST_RETRIEVAL_MODE": "lexical", "EDUASSIST_MIN_VECTOR_SCORE": "0.70"},
        load_dotenv_file=False,
        streamlit_secrets={},
    )
    assert cfg_lex.retrieval_mode == "lexical"
    assert cfg_lex.min_vector_score == 0.70

    cfg_bad = load_config(
        env={"EDUASSIST_RETRIEVAL_MODE": "invalid_mode"},
        load_dotenv_file=False,
        streamlit_secrets={},
    )
    assert cfg_bad.retrieval_mode == "hybrid"
    assert any("EDUASSIST_RETRIEVAL_MODE" in w for w in cfg_bad.config_warnings)


def test_orchestrator_end_to_end_with_hybrid_rag_and_knowledge_gap_escalation(tmp_path) -> None:
    store = SessionStore(tmp_path / "orch_rag.sqlite3", seed_on_empty=True)
    cfg = load_config(env={"EDUASSIST_RETRIEVAL_MODE": "hybrid"}, load_dotenv_file=False, streamlit_secrets={})
    orch = EduAssistOrchestrator(store=store, config=cfg)

    # In-scope paraphrased query retrieves KB-010 via hybrid RAG
    outcome_ok = orch.handle_student_inquiry(
        query="Why are all the other students' comments invisible until I write my own response?"
    )
    assert outcome_ok.retrieval_hits
    assert outcome_ok.retrieval_hits[0].article.article_id == "KB-010"
    assert outcome_ok.retrieval_hits[0].retrieval_mode == "hybrid"

    # Out-of-scope query still triggers knowledge-gap escalation cleanly
    outcome_gap = orch.handle_student_inquiry(
        query="How do I reserve a private study room at the main campus library?"
    )
    assert outcome_gap.retrieval_hits == []
    assert outcome_gap.interaction.escalated is True


def test_retrieval_eval_harness_passes_regression_gates() -> None:
    report = run_retrieval_benchmark()
    failures = check_regression_gates(report)
    assert failures == [], f"Retrieval regression gates failed: {failures}"
    assert report["summary"]["overall_all_splits"]["hybrid"]["negative_rejection_rate"] == 1.0
