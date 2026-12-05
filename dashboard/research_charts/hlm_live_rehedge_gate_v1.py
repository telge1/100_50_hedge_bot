"""Dynamic Re-Hedge V1 — execution and native price amend gates (default OFF)."""

from __future__ import annotations

import os

RE_HEDGE_ACTION = "re_hedge_50"
RE_HEDGE_REAL_KIND = "re_hedge_real"


def rehedge_execution_enabled() -> bool:
    raw = os.environ.get("HLM_REHEDGE_EXECUTION_ENABLED", "").strip().lower()
    return raw in ("1", "true", "yes", "on")


def rehedge_native_amend_enabled() -> bool:
    raw = os.environ.get("HLM_REHEDGE_NATIVE_AMEND", "").strip().lower()
    if raw:
        return raw in ("1", "true", "yes", "on")
    return False