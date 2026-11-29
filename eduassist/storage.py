"""Session-isolated SQLite persistence with immutable AI records and append-only human reviews."""

from __future__ import annotations

import json
import os
import sqlite3
import tempfile
import time
from pathlib import Path
from typing import Any

from eduassist.config import SEED_DATA_DIR
from eduassist.guardrails import run_stage_a_checks
from eduassist.kb_retrieval import build_source_snapshots
from eduassist.models import (
    EvaluationResult,
    HumanReviewRecord,
    KBArticle,
    ProductOpportunity,
    RawCriterionScoreInput,
    RawEvaluatorPayload,
    RubricVersion,
    SimulatedTicket,
    SupportInteraction,
    WorkflowRules,
    utc_now_iso,
)
from eduassist.rubric_engine import aggregate_evaluation_stage_c


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS kb_articles (
    article_id TEXT PRIMARY KEY,
    version INTEGER NOT NULL,
    title TEXT NOT NULL,
    category TEXT NOT NULL,
    content TEXT NOT NULL,
    keywords_json TEXT NOT NULL,
    is_enabled INTEGER NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS workflow_rules (
    rule_id TEXT PRIMARY KEY,
    version INTEGER NOT NULL,
    config_json TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS rubric_versions (
    rubric_id TEXT NOT NULL,
    version INTEGER NOT NULL,
    name TEXT NOT NULL,
    passing_threshold REAL NOT NULL,
    is_active INTEGER NOT NULL,
    change_note TEXT NOT NULL,
    rubric_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (rubric_id, version)
);

CREATE TABLE IF NOT EXISTS interactions (
    interaction_id TEXT PRIMARY KEY,
    data_source_tier TEXT NOT NULL,
    created_at TEXT NOT NULL,
    interaction_json TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS evaluations (
    evaluation_id TEXT PRIMARY KEY,
    interaction_id TEXT NOT NULL,
    rubric_id TEXT NOT NULL,
    rubric_version INTEGER NOT NULL,
    is_primary INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    evaluation_json TEXT NOT NULL,
    FOREIGN KEY (interaction_id) REFERENCES interactions(interaction_id)
);

CREATE TABLE IF NOT EXISTS human_reviews (
    review_id TEXT PRIMARY KEY,
    interaction_id TEXT NOT NULL,
    evaluation_id TEXT NOT NULL,
    created_at TEXT NOT NULL,
    review_json TEXT NOT NULL,
    FOREIGN KEY (interaction_id) REFERENCES interactions(interaction_id),
    FOREIGN KEY (evaluation_id) REFERENCES evaluations(evaluation_id)
);

CREATE TABLE IF NOT EXISTS product_opportunities (
    opportunity_id TEXT PRIMARY KEY,
    updated_at TEXT NOT NULL,
    opportunity_json TEXT NOT NULL
);

-- Database-level append-only protection for historical records (defense in depth; anyone with
-- direct file access can still drop these triggers, so this is not tamper-proofing).
CREATE TRIGGER IF NOT EXISTS rubric_versions_no_content_update
BEFORE UPDATE ON rubric_versions
WHEN NEW.rubric_id IS NOT OLD.rubric_id OR NEW.version IS NOT OLD.version OR NEW.name IS NOT OLD.name
  OR NEW.passing_threshold IS NOT OLD.passing_threshold OR NEW.change_note IS NOT OLD.change_note
  OR NEW.rubric_json IS NOT OLD.rubric_json OR NEW.created_at IS NOT OLD.created_at
BEGIN SELECT RAISE(ABORT, 'Historical rubric versions are immutable (only is_active may change).'); END;

CREATE TRIGGER IF NOT EXISTS rubric_versions_no_delete
BEFORE DELETE ON rubric_versions
BEGIN SELECT RAISE(ABORT, 'Historical rubric versions cannot be deleted.'); END;

CREATE TRIGGER IF NOT EXISTS interactions_no_update BEFORE UPDATE ON interactions
BEGIN SELECT RAISE(ABORT, 'Interaction records are append-only.'); END;
CREATE TRIGGER IF NOT EXISTS interactions_no_delete BEFORE DELETE ON interactions
BEGIN SELECT RAISE(ABORT, 'Interaction records are append-only.'); END;

CREATE TRIGGER IF NOT EXISTS evaluations_no_update BEFORE UPDATE ON evaluations
BEGIN SELECT RAISE(ABORT, 'Evaluation records are append-only.'); END;
CREATE TRIGGER IF NOT EXISTS evaluations_no_delete BEFORE DELETE ON evaluations
BEGIN SELECT RAISE(ABORT, 'Evaluation records are append-only.'); END;

CREATE TRIGGER IF NOT EXISTS human_reviews_no_update BEFORE UPDATE ON human_reviews
BEGIN SELECT RAISE(ABORT, 'Human review decisions are append-only.'); END;
CREATE TRIGGER IF NOT EXISTS human_reviews_no_delete BEFORE DELETE ON human_reviews
BEGIN SELECT RAISE(ABORT, 'Human review decisions are append-only.'); END;
"""

# Abandoned per-visitor databases older than this (by last-activity mtime) are swept on new session creation.
SESSION_DB_MAX_IDLE_SECONDS = 24 * 60 * 60


def sweep_idle_session_databases(root: Path, *, max_idle_seconds: int, keep: Path | None = None) -> int:
    """Delete eduassist_*.sqlite3 files (and SQLite sidecars) idle longer than max_idle_seconds. Best effort."""
    removed = 0
    cutoff = time.time() - max(60, int(max_idle_seconds))
    for db in root.glob("eduassist_*.sqlite3"):
        if keep is not None and db.resolve() == keep.resolve():
            continue
        try:
            if db.stat().st_mtime >= cutoff:
                continue
            for path in (db, Path(f"{db}-journal"), Path(f"{db}-wal"), Path(f"{db}-shm")):
                if path.exists():
                    path.unlink()
            removed += 1
        except OSError:
            continue
    return removed


def load_demo_scenarios() -> dict[str, dict[str, Any]]:
    path = SEED_DATA_DIR / "demo_scenarios.json"
    return json.loads(path.read_text(encoding="utf-8"))


class SessionStore:
    """Isolated SQLite store for a single user/visitor session or test case."""

    def __init__(self, db_path: str | Path, seed_on_empty: bool = True) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()
        if seed_on_empty and self._is_empty():
            self.seed_defaults()

    @classmethod
    def create_isolated_session(
        cls,
        session_id: str,
        base_dir: Path | None = None,
        max_idle_seconds: int = SESSION_DB_MAX_IDLE_SECONDS,
    ) -> "SessionStore":
        """Provision (or reopen) a dedicated SQLite DB isolated to one browser/test session.

        Opening a session refreshes its file mtime (last-activity marker); databases idle for longer
        than ``max_idle_seconds`` are swept. Active sessions are touched on every rerun, so they are
        never swept while in use.
        """
        root = base_dir or (Path(tempfile.gettempdir()) / "eduassist_sessions")
        root.mkdir(parents=True, exist_ok=True)
        safe_id = "".join(ch for ch in session_id if ch.isalnum() or ch in ("-", "_"))[:48] or "session"
        db_path = root / f"eduassist_{safe_id}.sqlite3"
        store = cls(db_path, seed_on_empty=True)
        try:
            os.utime(db_path, None)
        except OSError:
            pass
        sweep_idle_session_databases(root, max_idle_seconds=max_idle_seconds, keep=db_path)
        return store

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(SCHEMA_SQL)

    def _is_empty(self) -> bool:
        with self._connect() as conn:
            row = conn.execute("SELECT COUNT(*) AS cnt FROM kb_articles").fetchone()
            return int(row["cnt"]) == 0

    def seed_defaults(self) -> None:
        """Seed read-only synthetic KB, default rubric v1, workflow rules, and clearly labeled demo history."""
        kb_data = json.loads((SEED_DATA_DIR / "kb_articles.json").read_text(encoding="utf-8"))
        articles = [KBArticle.model_validate(item) for item in kb_data]
        for article in articles:
            self.upsert_kb_article(article, bump_version=False)

        rules_data = json.loads((SEED_DATA_DIR / "default_workflow_rules.json").read_text(encoding="utf-8"))
        rules = WorkflowRules.model_validate(rules_data)
        self.save_workflow_rules(rules, bump_version=False)

        rubric_data = json.loads((SEED_DATA_DIR / "default_rubric.json").read_text(encoding="utf-8"))
        rubric = RubricVersion.model_validate(rubric_data)
        self.save_rubric_version(rubric)

        # Seed clearly labeled synthetic demonstration history
        history_path = SEED_DATA_DIR / "seeded_history.json"
        if history_path.exists():
            history_blob = json.loads(history_path.read_text(encoding="utf-8"))
            for item in history_blob.get("seeded_interactions", []):
                self._seed_historical_interaction(item, articles, rubric, rules)
            for opp_raw in history_blob.get("seeded_opportunities", []):
                self.save_opportunity(ProductOpportunity.model_validate(opp_raw))

    def _seed_historical_interaction(
        self,
        item: dict[str, Any],
        articles: list[KBArticle],
        rubric: RubricVersion,
        rules: WorkflowRules,
    ) -> None:
        citations = list(item.get("citations", []))
        evidence_quotes = dict(item.get("evidence_quotes", {}))
        escalated = bool(item.get("escalated", False))
        clarification = bool(item.get("clarification_asked", False))
        esc_reasons = list(item.get("escalation_reasons", []))
        created_at = item.get("created_at", utc_now_iso())

        ticket = None
        if escalated:
            priority = "urgent" if item["intent"] in ("quiz_technical", "student_distress") else "high"
            ticket = SimulatedTicket(
                ticket_id=f"SIM-{item['interaction_id'].upper()}",
                priority=priority,
                summary=f"Escalated {item['intent'].replace('_', ' ')} inquiry",
                escalation_reasons=esc_reasons,
                student_query=item["student_query"],
                conversation_excerpt=[
                    {"role": "student", "content": item["student_query"]},
                    {"role": "assistant", "content": item["response_text"]},
                ],
                created_at=created_at,
            )

        interaction = SupportInteraction(
            interaction_id=item["interaction_id"],
            session_tag="seeded_demo_history",
            data_source_tier="seeded_demo_history",
            conversation=[
                {"role": "student", "content": item["student_query"]},
                {"role": "assistant", "content": item["response_text"]},
            ],
            student_query=item["student_query"],
            intent=item["intent"],
            response_text=item["response_text"],
            citations=citations,
            evidence_quotes=evidence_quotes,
            source_snapshots=build_source_snapshots(citations, articles),
            clarification_asked=clarification,
            escalated=escalated,
            escalation_reasons=esc_reasons,
            ticket=ticket,
            execution_source="synthetic_demo_fixture",
            model_name="synthetic-demo-fixture-v1",
            latency_ms=42,
            created_at=created_at,
        )
        self.save_interaction(interaction)

        stage_a = run_stage_a_checks(
            query=interaction.student_query,
            response_text=interaction.response_text,
            citations=citations,
            evidence_quotes=evidence_quotes,
            escalated=escalated,
            clarification_asked=clarification,
            all_articles=articles,
            workflow_rules=rules,
        )
        raw_payload = RawEvaluatorPayload(
            rubric_version=rubric.version,
            criterion_scores=[RawCriterionScoreInput.model_validate(s) for s in item["raw_scores"]],
            summary="Seeded synthetic demonstration evaluation fixture.",
        )
        evaluation = aggregate_evaluation_stage_c(
            interaction_id=interaction.interaction_id,
            rubric=rubric,
            stage_a=stage_a,
            raw_payload=raw_payload,
            workflow_rules=rules,
            execution_source="synthetic_demo_fixture",
            model_name="synthetic-demo-fixture-v1",
            latency_ms=18,
            is_primary=True,
        )
        evaluation.created_at = created_at
        self.save_evaluation(evaluation)

        review_raw = item.get("review")
        if review_raw:
            review = HumanReviewRecord(
                interaction_id=interaction.interaction_id,
                evaluation_id=evaluation.evaluation_id,
                reviewer_name=review_raw["reviewer_name"],
                response_disposition=review_raw["response_disposition"],
                evaluator_agreement=review_raw["evaluator_agreement"],
                corrected_response=review_raw.get("corrected_response", ""),
                notes=review_raw.get("notes", ""),
                created_at=created_at,
            )
            self.save_human_review(review)

    # --- Knowledge Base ---

    def list_kb_articles(self, include_disabled: bool = True) -> list[KBArticle]:
        sql = "SELECT * FROM kb_articles"
        if not include_disabled:
            sql += " WHERE is_enabled = 1"
        sql += " ORDER BY article_id ASC"
        with self._connect() as conn:
            rows = conn.execute(sql).fetchall()
        return [
            KBArticle(
                article_id=r["article_id"],
                version=r["version"],
                title=r["title"],
                category=r["category"],
                content=r["content"],
                keywords=json.loads(r["keywords_json"]),
                is_enabled=bool(r["is_enabled"]),
                updated_at=r["updated_at"],
            )
            for r in rows
        ]

    def get_kb_article(self, article_id: str) -> KBArticle | None:
        with self._connect() as conn:
            r = conn.execute(
                "SELECT * FROM kb_articles WHERE article_id = ?", (article_id,)
            ).fetchone()
        if not r:
            return None
        return KBArticle(
            article_id=r["article_id"],
            version=r["version"],
            title=r["title"],
            category=r["category"],
            content=r["content"],
            keywords=json.loads(r["keywords_json"]),
            is_enabled=bool(r["is_enabled"]),
            updated_at=r["updated_at"],
        )

    def upsert_kb_article(self, article: KBArticle, bump_version: bool = True) -> KBArticle:
        existing = self.get_kb_article(article.article_id)
        if existing and bump_version:
            article = article.model_copy(
                update={"version": existing.version + 1, "updated_at": utc_now_iso()}
            )
        else:
            article = article.model_copy(update={"updated_at": utc_now_iso()})
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO kb_articles (article_id, version, title, category, content, keywords_json, is_enabled, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(article_id) DO UPDATE SET
                    version=excluded.version,
                    title=excluded.title,
                    category=excluded.category,
                    content=excluded.content,
                    keywords_json=excluded.keywords_json,
                    is_enabled=excluded.is_enabled,
                    updated_at=excluded.updated_at
                """,
                (
                    article.article_id,
                    article.version,
                    article.title,
                    article.category,
                    article.content,
                    json.dumps(article.keywords),
                    1 if article.is_enabled else 0,
                    article.updated_at,
                ),
            )
        return article

    def create_kb_article(self, article: KBArticle) -> KBArticle:
        """Create a NEW article. Refuses existing IDs (edits must go through the versioned edit workflow)."""
        if self.get_kb_article(article.article_id) is not None:
            raise ValueError(
                f"Knowledge article '{article.article_id}' already exists. Use the edit form to create a new version."
            )
        return self.upsert_kb_article(article.model_copy(update={"version": 1}), bump_version=False)

    def set_kb_article_enabled(self, article_id: str, enabled: bool) -> KBArticle:
        existing = self.get_kb_article(article_id)
        if not existing:
            raise KeyError(f"KB article '{article_id}' not found.")
        updated = existing.model_copy(update={"is_enabled": enabled})
        return self.upsert_kb_article(updated, bump_version=False)

    # --- Workflow Rules ---

    def get_workflow_rules(self) -> WorkflowRules:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT config_json FROM workflow_rules WHERE rule_id = 'default-workflow-rules'"
            ).fetchone()
        if not row:
            return WorkflowRules()
        return WorkflowRules.model_validate_json(row["config_json"])

    def save_workflow_rules(self, rules: WorkflowRules, bump_version: bool = True) -> WorkflowRules:
        with self._connect() as conn:
            existing = conn.execute(
                "SELECT version FROM workflow_rules WHERE rule_id = ?", (rules.rule_id,)
            ).fetchone()
            next_ver = (int(existing["version"]) + 1) if (existing and bump_version) else rules.version
            updated = rules.model_copy(update={"version": next_ver, "updated_at": utc_now_iso()})
            conn.execute(
                """
                INSERT INTO workflow_rules (rule_id, version, config_json, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(rule_id) DO UPDATE SET
                    version=excluded.version,
                    config_json=excluded.config_json,
                    updated_at=excluded.updated_at
                """,
                (updated.rule_id, updated.version, updated.model_dump_json(), updated.updated_at),
            )
        return updated

    # --- Immutable Rubric Versions ---

    def save_rubric_version(self, rubric: RubricVersion) -> RubricVersion:
        """Persist a new immutable rubric version. Rejects overwriting an existing version number."""
        with self._connect() as conn:
            exists = conn.execute(
                "SELECT 1 FROM rubric_versions WHERE rubric_id = ? AND version = ?",
                (rubric.rubric_id, rubric.version),
            ).fetchone()
            if exists:
                raise ValueError(
                    f"Rubric '{rubric.rubric_id}' v{rubric.version} already exists and is immutable."
                )
            if rubric.is_active:
                conn.execute(
                    "UPDATE rubric_versions SET is_active = 0 WHERE rubric_id = ?",
                    (rubric.rubric_id,),
                )
            conn.execute(
                """
                INSERT INTO rubric_versions
                (rubric_id, version, name, passing_threshold, is_active, change_note, rubric_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    rubric.rubric_id,
                    rubric.version,
                    rubric.name,
                    rubric.passing_threshold,
                    1 if rubric.is_active else 0,
                    rubric.change_note,
                    rubric.model_dump_json(),
                    rubric.created_at,
                ),
            )
        return rubric

    def get_active_rubric(self, rubric_id: str = "std-support-quality") -> RubricVersion:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT rubric_json FROM rubric_versions
                WHERE rubric_id = ? AND is_active = 1
                ORDER BY version DESC LIMIT 1
                """,
                (rubric_id,),
            ).fetchone()
        if not row:
            raise KeyError(f"No active rubric found for '{rubric_id}'.")
        return RubricVersion.model_validate_json(row["rubric_json"])

    def get_rubric_version(self, rubric_id: str, version: int) -> RubricVersion | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT rubric_json, is_active FROM rubric_versions WHERE rubric_id = ? AND version = ?",
                (rubric_id, version),
            ).fetchone()
        if not row:
            return None
        parsed = RubricVersion.model_validate_json(row["rubric_json"])
        return parsed.model_copy(update={"is_active": bool(row["is_active"])})

    def list_rubric_versions(self, rubric_id: str = "std-support-quality") -> list[RubricVersion]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT rubric_json, is_active FROM rubric_versions
                WHERE rubric_id = ?
                ORDER BY version DESC
                """,
                (rubric_id,),
            ).fetchall()
        return [
            RubricVersion.model_validate_json(r["rubric_json"]).model_copy(
                update={"is_active": bool(r["is_active"])}
            )
            for r in rows
        ]

    # --- Immutable Interactions & Evaluations ---

    def save_interaction(self, interaction: SupportInteraction) -> SupportInteraction:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO interactions (interaction_id, data_source_tier, created_at, interaction_json)
                VALUES (?, ?, ?, ?)
                """,
                (
                    interaction.interaction_id,
                    interaction.data_source_tier,
                    interaction.created_at,
                    interaction.model_dump_json(),
                ),
            )
        return interaction

    def get_interaction(self, interaction_id: str) -> SupportInteraction | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT interaction_json FROM interactions WHERE interaction_id = ?",
                (interaction_id,),
            ).fetchone()
        return SupportInteraction.model_validate_json(row["interaction_json"]) if row else None

    def list_interactions(self, data_source_tier: str | None = None) -> list[SupportInteraction]:
        sql = "SELECT interaction_json FROM interactions"
        params: tuple[Any, ...] = ()
        if data_source_tier:
            sql += " WHERE data_source_tier = ?"
            params = (data_source_tier,)
        sql += " ORDER BY created_at DESC"
        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [SupportInteraction.model_validate_json(r["interaction_json"]) for r in rows]

    def save_evaluation(self, evaluation: EvaluationResult) -> EvaluationResult:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO evaluations
                (evaluation_id, interaction_id, rubric_id, rubric_version, is_primary, created_at, evaluation_json)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    evaluation.evaluation_id,
                    evaluation.interaction_id,
                    evaluation.rubric_id,
                    evaluation.rubric_version,
                    1 if evaluation.is_primary else 0,
                    evaluation.created_at,
                    evaluation.model_dump_json(),
                ),
            )
        return evaluation

    def list_evaluations(
        self, interaction_id: str | None = None, primary_only: bool = False
    ) -> list[EvaluationResult]:
        clauses: list[str] = []
        params: list[Any] = []
        if interaction_id:
            clauses.append("interaction_id = ?")
            params.append(interaction_id)
        if primary_only:
            clauses.append("is_primary = 1")
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        with self._connect() as conn:
            rows = conn.execute(
                f"SELECT evaluation_json FROM evaluations{where} ORDER BY created_at DESC",
                tuple(params),
            ).fetchall()
        return [EvaluationResult.model_validate_json(r["evaluation_json"]) for r in rows]

    def get_primary_evaluation(self, interaction_id: str) -> EvaluationResult | None:
        evals = self.list_evaluations(interaction_id=interaction_id, primary_only=True)
        return evals[0] if evals else None

    # --- Append-Only Human Reviews (Strict Separation from AI Records) ---

    def save_human_review(self, review: HumanReviewRecord) -> HumanReviewRecord:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO human_reviews (review_id, interaction_id, evaluation_id, created_at, review_json)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    review.review_id,
                    review.interaction_id,
                    review.evaluation_id,
                    review.created_at,
                    review.model_dump_json(),
                ),
            )
        return review

    def list_human_reviews(self, interaction_id: str | None = None) -> list[HumanReviewRecord]:
        sql = "SELECT review_json FROM human_reviews"
        params: tuple[Any, ...] = ()
        if interaction_id:
            sql += " WHERE interaction_id = ?"
            params = (interaction_id,)
        sql += " ORDER BY created_at DESC"
        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [HumanReviewRecord.model_validate_json(r["review_json"]) for r in rows]

    # --- Product Opportunities ---

    def save_opportunity(self, opportunity: ProductOpportunity) -> ProductOpportunity:
        updated = opportunity.model_copy(update={"updated_at": utc_now_iso()})
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO product_opportunities (opportunity_id, updated_at, opportunity_json)
                VALUES (?, ?, ?)
                ON CONFLICT(opportunity_id) DO UPDATE SET
                    updated_at=excluded.updated_at,
                    opportunity_json=excluded.opportunity_json
                """,
                (updated.opportunity_id, updated.updated_at, updated.model_dump_json()),
            )
        return updated

    def list_opportunities(self) -> list[ProductOpportunity]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT opportunity_json FROM product_opportunities ORDER BY updated_at DESC"
            ).fetchall()
        opps = [ProductOpportunity.model_validate_json(r["opportunity_json"]) for r in rows]
        opps.sort(key=lambda o: (-o.rice_score, o.title))
        return opps
