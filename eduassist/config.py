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
    request_timeout_seconds: int = 30
    max_retries: int = 2
    # Pre-next-call estimated spend alert threshold (not a billing hard cap)
    estimated_budget_alert_usd: float = 1.00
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


def load_config(env: dict[str, str] | None = None, load_dotenv_file: bool = True) -> AppConfig:
    """Load configuration safely. Any malformed or partial live setup falls back to demo."""
    if env is None:
        if load_dotenv_file:
            load_dotenv(PROJECT_ROOT / ".env", override=False)
        source_env = dict(os.environ)
    else:
        source_env = dict(env)

    warnings: list[str] = []
    public_locked = (
        _parse_bool(source_env.get("EDUASSIST_PUBLIC_DEMO_LOCK"))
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
    for w in (w1, w2, w3, w4, w5):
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
        request_timeout_seconds=timeout_s,
        max_retries=max_retries,
        estimated_budget_alert_usd=budget_alert,
        config_warnings=warnings,
    )
