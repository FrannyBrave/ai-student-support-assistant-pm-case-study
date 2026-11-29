"""Safe tabular export helpers."""

from __future__ import annotations

from typing import Any

import pandas as pd

# Characters that make spreadsheet applications interpret a cell as a formula (OWASP CSV injection).
_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r", "\n")


def sanitize_csv_cell(value: Any) -> Any:
    """Neutralize spreadsheet formulas in untrusted text cells; numbers and non-text values pass through."""
    if not isinstance(value, str) or not value:
        return value
    stripped = value.lstrip("  ​﻿\x00\x01\x02\x03\x04\x05\x06\x07\x08\x0b\x0c")
    if value[0] in _FORMULA_PREFIXES or (stripped and stripped[0] in _FORMULA_PREFIXES):
        return "'" + value
    return value


def dataframe_to_safe_csv(df: pd.DataFrame) -> bytes:
    safe = df.copy()
    for col in safe.columns:
        if safe[col].dtype == object:
            safe[col] = safe[col].map(sanitize_csv_cell)
    return safe.to_csv(index=False).encode("utf-8")
