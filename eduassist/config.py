"""Fail-safe runtime configuration and resource-limit management.

Public Demo Mode is ALWAYS the fail-safe default. Live Claude API execution
requires explicit opt-in via BOTH environment flags and a non-empty API key.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SEED_DATA_DIR = PROJECT_ROOT / "data" / "seed"
EVALS_DIR = PROJECT_ROOT / "evals"

# Approximate token pricing (USD per 1M tokens) for telemetry estimation only.
# Clearly documented as estimated expenditure, not billing-provider invoicing.
MODEL_PRICING_PER_MILLION: dict[str, tuple[float, float]] = {
    "claude-haiku-4-5-20251001": (1.00, 5.00),
    "claude-sonnet-4-6": (3.00, 15.00),
    "claude-3-5-haiku-20241022": (0.80, 4.00),
    "claude-3-5-sonnet-20241022": (3.00, 15.00),
}


def estimate_cost_usd(model_name: str, input_tokens: int, output_tokens: int) -> float:
    """Estimate USD cost from token counts. Returns 0.0 for non-billable demo models."""
    if not model_name or model_name.startswith(("demo-", "deterministic-")):
        return 0.0
    in_rate, out_rate = MODEL_PRICING_PER_MILLION.get(model_name, (3.00, 15.00))
    cost = (max(0, input_tokens) / 1_000_000.0) * in_rate + (
        max(0, output_tokens) / 1_000_000.0
    ) * out_rate
    return round(cost, 6)


def _parse_bool(value: str | None) -> bool:
    return (value or "").strip().lower() in {"1", "true", "yes", "on"}


_LOCK_OFF_VALUES = frozenset({"0", "false", "no", "off"})


def _parse_lock(value: str | None) -> tuple[bool, str | None]:
    """Fail-closed lock parsing: any non-empty value other than an explicit 'off' value LOCKS the deployment."""
    raw = (value or "").strip().lower()
    if not raw:
        return False, None
    if raw in _LOCK_OFF_VALUES:
        return False, None
    if raw in {"1", "true", "yes", "on"}:
        return True, None
    return True, f"Unrecognized EDUASSIST_PUBLIC_DEMO_LOCK value '{value}'; treated as LOCKED (fail-closed)."


def _parse_int(value: str | None, default: int, minimum: int, maximum: int) -> tuple[int, str | None]:
    if value is None or not value.strip():
        return default, None
    try:
        parsed = int(value.strip())
    except ValueError:
        return default, f"Invalid integer value '{value}'; defaulted to {default}."
    if parsed < minimum or parsed > maximum:
        clamped = max(minimum, min(maximum, parsed))
        return clamped, f"Value {parsed} out of bounds [{minimum}, {maximum}]; clamped to {clamped}."
    return parsed, None


def _parse_float(
    value: str | None, default: float, minimum: float, maximum: float
) -> tuple[float, str | None]:
    if value is None or not value.strip():
        return default, None
    try:
        parsed = float(value.strip())
    except ValueError:
        return default, f"Invalid float value '{value}'; defaulted to {default}."
    if parsed < minimum or parsed > maximum:
        clamped = max(minimum, min(maximum, parsed))
        return clamped, f"Value {parsed} out of bounds [{minimum}, {maximum}]; clamped to {clamped}."
    return parsed, None


@dataclass(frozen=True)
class AppConfig:
    """Resolved runtime configuration with strict demo fail-safe guarantees."""

    execution_mode: Literal["demo", "live"] = "demo"
    live_api_enabled: bool = False
    public_demo_locked: bool = False
    anthropic_api_key_present: bool = False
    responder_model: str = "claude-haiku-4-5-20251001"
    evaluator_model: str = "claude-sonnet-4-6"
    # Enforceable runtime limits
    max_live_calls_per_session: int = 20
    max_tokens_per_call: int = 1000
    evaluator_max_tokens_per_call: int = 1500
    request_timeout_seconds: int = 30
    max_retries: int = 2
    # Pre-next-call estimated spend alert threshold (not a billing hard cap)
    estimated_budget_alert_usd: float = 1.00
    # Hybrid RAG retrieval settings (default: local zero-cost Qdrant + FastEmbed + BM25 RRF)
    retrieval_mode: Literal["lexical", "vector", "hybrid"] = "hybrid"
    embedding_model: str = "BAAI/bge-small-en-v1.5"
    qdrant_url: str = ""
    min_vector_score: float = 0.66
    config_warnings: list[str] = field(default_factory=list)

    @property
    def is_live_allowed(self) -> bool:
        if self.public_demo_locked:
            return False
        return (
            self.execution_mode == "live"
            and self.live_api_enabled
            and self.anthropic_api_key_present
        )

    @property
    def mode_label(self) -> str:
        if self.public_demo_locked:
            return "Public Demo Mode (Deployment Locked)"
        if self.is_live_allowed:
            return "Live Claude API Mode (Opt-In)"
        return "Public Demo Mode (No Paid API Calls)"


def _read_streamlit_secrets() -> dict[str, str]:
    """Safely read flat string/bool/numeric keys from Streamlit secrets if running inside Streamlit."""
    try:
        import streamlit as st

        raw = st.secrets
        out: dict[str, str] = {}
        for key in (
            "EDUASSIST_PUBLIC_DEMO_LOCK",
            "EDUASSIST_EXECUTION_MODE",
            "EDUASSIST_ENABLE_LIVE_API",
            "ANTHROPIC_API_KEY",
            "EDUASSIST_RESPONDER_MODEL",
            "EDUASSIST_EVALUATOR_MODEL",
            "EDUASSIST_MAX_LIVE_CALLS_PER_SESSION",
            "EDUASSIST_MAX_TOKENS_PER_CALL",
            "EDUASSIST_EVALUATOR_MAX_TOKENS_PER_CALL",
            "EDUASSIST_ESTIMATED_BUDGET_ALERT_USD",
            "EDUASSIST_REQUEST_TIMEOUT_SECONDS",
            "EDUASSIST_MAX_RETRIES",
            "EDUASSIST_RETRIEVAL_MODE",
            "EDUASSIST_EMBEDDING_MODEL",
            "EDUASSIST_QDRANT_URL",
            "EDUASSIST_MIN_VECTOR_SCORE",
        ):
            if key in raw:
                val = raw[key]
                out[key] = str(val)
        return out
    except Exception:  # noqa: BLE001
        return {}


def load_config(
    env: dict[str, str] | None = None,
    load_dotenv_file: bool = True,
    streamlit_secrets: dict[str, str] | None = None,
) -> AppConfig:
    """Load configuration safely across env vars and optional Streamlit secrets.

    Security invariant: If EITHER environment variables OR Streamlit secrets enable
    EDUASSIST_PUBLIC_DEMO_LOCK (or cloud host indicators exist), permissive live-mode
    settings in either source CANNOT override the lock.
    """
    if env is None:
        if load_dotenv_file:
            load_dotenv(PROJECT_ROOT / ".env", override=False)
        env_map = dict(os.environ)
        secrets_map = (
            dict(streamlit_secrets)
            if streamlit_secrets is not None
            else _read_streamlit_secrets()
        )
    else:
        env_map = dict(env)
        secrets_map = dict(streamlit_secrets or {})

    # Merge with env taking precedence for normal settings, EXCEPT public lock is OR-ed (fail-closed)
    source_env = {**secrets_map, **env_map}

    warnings: list[str] = []
    env_lock, env_lock_warning = _parse_lock(env_map.get("EDUASSIST_PUBLIC_DEMO_LOCK"))
    secrets_lock, secrets_lock_warning = _parse_lock(secrets_map.get("EDUASSIST_PUBLIC_DEMO_LOCK"))
    for w in (env_lock_warning, secrets_lock_warning):
        if w:
            warnings.append(w)
    public_locked = (
        env_lock
        or secrets_lock
        or bool((source_env.get("STREAMLIT_SHARING_MODE") or "").strip())
        or _parse_bool(source_env.get("STREAMLIT_CLOUD"))
    )
    raw_mode = (source_env.get("EDUASSIST_EXECUTION_MODE") or "demo").strip().lower()
    explicit_opt_in = _parse_bool(source_env.get("EDUASSIST_ENABLE_LIVE_API"))
    api_key = (source_env.get("ANTHROPIC_API_KEY") or "").strip()
    key_present = bool(api_key)

    if raw_mode not in {"demo", "live"}:
        warnings.append(
            f"Unrecognized EDUASSIST_EXECUTION_MODE='{raw_mode}'; failing safely to 'demo'."
        )
        raw_mode = "demo"

    resolved_mode: Literal["demo", "live"] = "demo"
    if public_locked:
        if raw_mode == "live" or explicit_opt_in:
            warnings.append(
                "Public deployment lock is active (EDUASSIST_PUBLIC_DEMO_LOCK / cloud host); permissive live-mode settings were ignored."
            )
    elif raw_mode == "live":
        if not explicit_opt_in:
            warnings.append(
                "EDUASSIST_EXECUTION_MODE=live ignored because EDUASSIST_ENABLE_LIVE_API is not 'true'. Failing safely to Public Demo Mode."
            )
        elif not key_present:
            warnings.append(
                "EDUASSIST_EXECUTION_MODE=live ignored because ANTHROPIC_API_KEY is missing. Failing safely to Public Demo Mode."
            )
        else:
            resolved_mode = "live"

    max_calls, w1 = _parse_int(
        source_env.get("EDUASSIST_MAX_LIVE_CALLS_PER_SESSION"), default=20, minimum=1, maximum=200
    )
    max_tokens, w2 = _parse_int(
        source_env.get("EDUASSIST_MAX_TOKENS_PER_CALL"), default=1000, minimum=256, maximum=4096
    )
    eval_max_tokens, w2b = _parse_int(
        source_env.get("EDUASSIST_EVALUATOR_MAX_TOKENS_PER_CALL"),
        default=1500,
        minimum=512,
        maximum=4096,
    )
    timeout_s, w3 = _parse_int(
        source_env.get("EDUASSIST_REQUEST_TIMEOUT_SECONDS"), default=30, minimum=5, maximum=120
    )
    max_retries, w4 = _parse_int(
        source_env.get("EDUASSIST_MAX_RETRIES"), default=2, minimum=0, maximum=5
    )
    budget_alert, w5 = _parse_float(
        source_env.get("EDUASSIST_ESTIMATED_BUDGET_ALERT_USD"),
        default=1.00,
        minimum=0.05,
        maximum=25.00,
    )
    min_vec_score, w6 = _parse_float(
        source_env.get("EDUASSIST_MIN_VECTOR_SCORE"),
        default=0.66,
        minimum=0.0,
        maximum=1.0,
    )
    raw_retrieval_mode = (source_env.get("EDUASSIST_RETRIEVAL_MODE") or "hybrid").strip().lower()
    resolved_retrieval_mode: Literal["lexical", "vector", "hybrid"] = "hybrid"
    if raw_retrieval_mode in {"lexical", "vector", "hybrid"}:
        resolved_retrieval_mode = raw_retrieval_mode  # type: ignore[assignment]
    else:
        warnings.append(
            f"Unrecognized EDUASSIST_RETRIEVAL_MODE='{raw_retrieval_mode}'; defaulted to 'hybrid'."
        )
    for w in (w1, w2, w2b, w3, w4, w5, w6):
        if w:
            warnings.append(w)

    return AppConfig(
        execution_mode=resolved_mode,
        live_api_enabled=(not public_locked) and explicit_opt_in and resolved_mode == "live",
        public_demo_locked=public_locked,
        anthropic_api_key_present=key_present,
        responder_model=(
            source_env.get("EDUASSIST_RESPONDER_MODEL") or "claude-haiku-4-5-20251001"
        ).strip(),
        evaluator_model=(
            source_env.get("EDUASSIST_EVALUATOR_MODEL") or "claude-sonnet-4-6"
        ).strip(),
        max_live_calls_per_session=max_calls,
        max_tokens_per_call=max_tokens,
        evaluator_max_tokens_per_call=eval_max_tokens,
        request_timeout_seconds=timeout_s,
        max_retries=max_retries,
        estimated_budget_alert_usd=budget_alert,
        retrieval_mode=resolved_retrieval_mode,
        embedding_model=(
            source_env.get("EDUASSIST_EMBEDDING_MODEL") or "BAAI/bge-small-en-v1.5"
        ).strip(),
        qdrant_url=(source_env.get("EDUASSIST_QDRANT_URL") or "").strip(),
        min_vector_score=min_vec_score,
        config_warnings=warnings,
    )
