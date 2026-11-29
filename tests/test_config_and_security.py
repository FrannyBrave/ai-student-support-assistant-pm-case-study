"""Behavioral tests for fail-safe execution modes, resource limits, and malformed model outputs."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from eduassist.ai_adapters import (
    ClaudeEvaluatorAdapter,
    ClaudeSupportAdapter,
    LiveExecutionBlockedError,
    SessionUsageTracker,
)
from eduassist.config import load_config
from eduassist.evaluator import HybridEvaluator
from eduassist.storage import SessionStore


def test_public_demo_is_failsafe_even_with_api_key_present() -> None:
    cfg = load_config(
        env={"ANTHROPIC_API_KEY": "sk-ant-fake-key-should-not-enable-live"},
        load_dotenv_file=False,
    )
    assert cfg.execution_mode == "demo"
    assert cfg.is_live_allowed is False
    assert cfg.anthropic_api_key_present is True


def test_malformed_or_partial_live_config_fails_safely_to_demo() -> None:
    # Mode=live without opt-in flag
    cfg1 = load_config(
        env={
            "EDUASSIST_EXECUTION_MODE": "live",
            "EDUASSIST_ENABLE_LIVE_API": "false",
            "ANTHROPIC_API_KEY": "sk-ant-fake",
        },
        load_dotenv_file=False,
    )
    assert cfg1.execution_mode == "demo"
    assert cfg1.is_live_allowed is False
    assert any("EDUASSIST_ENABLE_LIVE_API" in w for w in cfg1.config_warnings)

    # Mode=live + opt-in without API key
    cfg2 = load_config(
        env={
            "EDUASSIST_EXECUTION_MODE": "live",
            "EDUASSIST_ENABLE_LIVE_API": "true",
            "ANTHROPIC_API_KEY": "",
        },
        load_dotenv_file=False,
    )
    assert cfg2.execution_mode == "demo"
    assert cfg2.is_live_allowed is False
    assert any("ANTHROPIC_API_KEY" in w for w in cfg2.config_warnings)

    # Unrecognized execution mode + malformed numeric bounds
    cfg3 = load_config(
        env={
            "EDUASSIST_EXECUTION_MODE": "production_yolo",
            "EDUASSIST_MAX_LIVE_CALLS_PER_SESSION": "not-an-int",
        },
        load_dotenv_file=False,
    )
    assert cfg3.execution_mode == "demo"
    assert cfg3.max_live_calls_per_session == 20
    assert len(cfg3.config_warnings) >= 2


def test_claude_adapters_block_calls_in_demo_mode_and_enforce_session_caps() -> None:
    demo_cfg = load_config(env={"ANTHROPIC_API_KEY": "sk-fake"}, load_dotenv_file=False)
    tracker = SessionUsageTracker()
    adapter = ClaudeSupportAdapter(demo_cfg, tracker)
    with pytest.raises(LiveExecutionBlockedError):
        adapter.generate_support_response(
            query="How do I upload a PDF?",
            conversation=[],
            retrieval_hits=[],
            workflow_rules=SessionStore.create_isolated_session("cfg_test_1").get_workflow_rules(),
        )

    # Live config enforces hard call cap & estimated spend alert
    live_cfg = load_config(
        env={
            "EDUASSIST_EXECUTION_MODE": "live",
            "EDUASSIST_ENABLE_LIVE_API": "true",
            "ANTHROPIC_API_KEY": "sk-ant-test-only",
            "EDUASSIST_MAX_LIVE_CALLS_PER_SESSION": "2",
            "EDUASSIST_ESTIMATED_BUDGET_ALERT_USD": "0.50",
        },
        load_dotenv_file=False,
    )
    assert live_cfg.is_live_allowed is True
    tracker2 = SessionUsageTracker()
    tracker2.record(100, 100, 0.10)
    tracker2.record(100, 100, 0.10)
    with pytest.raises(LiveExecutionBlockedError, match="attempt limit"):
        tracker2.check_preflight(live_cfg)

    tracker3 = SessionUsageTracker()
    tracker3.record(1000, 1000, 0.55)
    with pytest.raises(LiveExecutionBlockedError, match="alert threshold"):
        tracker3.check_preflight(live_cfg)


def test_public_deployment_lock_cannot_be_overridden_by_permissive_live_settings() -> None:
    for lock_env in ({"EDUASSIST_PUBLIC_DEMO_LOCK": "true"}, {"STREAMLIT_SHARING_MODE": "streamlit"}):
        cfg = load_config(
            env={
                **lock_env,
                "EDUASSIST_EXECUTION_MODE": "live",
                "EDUASSIST_ENABLE_LIVE_API": "true",
                "ANTHROPIC_API_KEY": "sk-ant-should-be-blocked",
            },
            load_dotenv_file=False,
        )
        assert cfg.public_demo_locked is True
        assert cfg.execution_mode == "demo"
        assert cfg.is_live_allowed is False
        assert any("Public deployment lock" in w for w in cfg.config_warnings)


def test_cumulative_ledger_and_bounded_retries_preserve_escalation(tmp_path) -> None:
    ledger = tmp_path / "ledger.json"
    live_cfg = load_config(
        env={
            "EDUASSIST_EXECUTION_MODE": "live",
            "EDUASSIST_ENABLE_LIVE_API": "true",
            "ANTHROPIC_API_KEY": "sk-mock-only",
            "EDUASSIST_MAX_LIVE_CALLS_PER_SESSION": "4",
            "EDUASSIST_MAX_RETRIES": "2",
        },
        load_dotenv_file=False,
    )

    class _AlwaysTimeoutClient:
        def __init__(self) -> None:
            self.calls = 0
            self.messages = SimpleNamespace(create=self._create)

        def _create(self, **kwargs):  # noqa: ANN003
            self.calls += 1
            raise TimeoutError("Simulated 30s request timeout")

    t1 = SessionUsageTracker(ledger_path=ledger)
    timeout_client = _AlwaysTimeoutClient()
    adapter = ClaudeSupportAdapter(live_cfg, t1, client=timeout_client)
    store = SessionStore(tmp_path / "retry.sqlite3", seed_on_empty=True)

    resp = adapter.generate_support_response(
        query="How do I upload a PDF?",
        conversation=[],
        retrieval_hits=[],
        workflow_rules=store.get_workflow_rules(),
    )
    # 1 initial attempt + 2 bounded retries = 3 total attempts; fails safely with escalation=True
    assert timeout_client.calls == 3
    assert t1.attempts_made == 3
    assert t1.failed_attempts == 3
    assert resp.escalate is True
    assert any("Safe API failure fallback" in r for r in resp.escalation_reasons)

    # A second tracker reading the SAME persistent ledger inherits cumulative attempt count (3/4)
    t2 = SessionUsageTracker(ledger_path=ledger)
    assert t2.attempts_made == 3
    t2.record_attempt_start(role="evaluator", model="claude-sonnet-4-6")
    with pytest.raises(LiveExecutionBlockedError, match="attempt limit"):
        t2.check_preflight(live_cfg)


class _FakeClaudeClient:
    """Mock Anthropic client returning controlled malformed or valid JSON strings without network calls."""

    def __init__(self, text_output: str) -> None:
        self.text_output = text_output
        self.calls = 0
        self.messages = SimpleNamespace(create=self._create)

    def _create(self, **kwargs):  # noqa: ANN003
        self.calls += 1
        return SimpleNamespace(
            content=[SimpleNamespace(text=self.text_output)],
            usage=SimpleNamespace(input_tokens=120, output_tokens=60),
        )


def test_malformed_evaluator_outputs_fail_closed(tmp_path) -> None:
    store = SessionStore(tmp_path / "malformed.sqlite3", seed_on_empty=True)
    live_cfg = load_config(
        env={
            "EDUASSIST_EXECUTION_MODE": "live",
            "EDUASSIST_ENABLE_LIVE_API": "true",
            "ANTHROPIC_API_KEY": "sk-mock-only",
        },
        load_dotenv_file=False,
    )

    # Case 1: Invalid non-JSON output from evaluator
    fake_bad_json = _FakeClaudeClient("I think this looks great, 5 out of 5!")
    eval_adapter = ClaudeEvaluatorAdapter(live_cfg, SessionUsageTracker(), client=fake_bad_json)
    evaluator = HybridEvaluator(eval_adapter)

    res1 = evaluator.evaluate(
        interaction_id="int-bad-json",
        query="How do I upload a PDF?",
        response_text="Upload PDF up to 50 MB (KB-002).",
        citations=["KB-002"],
        evidence_quotes={"KB-002": "Northstar Learning accepts PDF, DOCX, PPTX, XLSX, PNG, and ZIP files up to 50 MB per submission."},
        escalated=False,
        clarification_asked=False,
        all_articles=store.list_kb_articles(include_disabled=True),
        retrieved_hits=None,
        rubric=store.get_active_rubric(),
        workflow_rules=store.get_workflow_rules(),
    )
    assert res1.evaluation_status == "invalid"
    assert res1.passed is False
    assert res1.overall_score is None
    assert res1.escalation_recommended is True
    assert fake_bad_json.calls == 1

    # Case 2: Valid JSON but missing required criterion & out-of-range score (99 on 1-5 scale)
    partial_json = """
    {
      "rubric_version": 1,
      "summary": "Broken payload",
      "criterion_scores": [
        {"criterion_id": "factual_accuracy", "score": 99, "evidence_quote": "", "explanation": "Way out of bounds"},
        {"criterion_id": "unknown_criterion", "score": 5, "evidence_quote": "", "explanation": "Invented criterion"}
      ]
    }
    """
    fake_bad_schema = _FakeClaudeClient(partial_json)
    evaluator2 = HybridEvaluator(
        ClaudeEvaluatorAdapter(live_cfg, SessionUsageTracker(), client=fake_bad_schema)
    )
    res2 = evaluator2.evaluate(
        interaction_id="int-bad-scores",
        query="How do I upload a PDF?",
        response_text="Upload PDF up to 50 MB (KB-002).",
        citations=["KB-002"],
        evidence_quotes={},
        escalated=False,
        clarification_asked=False,
        all_articles=store.list_kb_articles(include_disabled=True),
        retrieved_hits=None,
        rubric=store.get_active_rubric(),
        workflow_rules=store.get_workflow_rules(),
    )
    assert res2.evaluation_status == "invalid"
    assert res2.passed is False
    assert res2.overall_score is None
    assert res2.escalation_recommended is True
    assert any("outside valid scale" in r for r in res2.invalid_reasons)
    assert any("Unknown criterion_id" in r for r in res2.invalid_reasons)
    assert any("Missing criterion score" in r for r in res2.invalid_reasons)
