"""P1HF-L — limit REAL hedge worker writes to initial open + partial TP + cancel."""

from __future__ import annotations

import os

# Authorized P1HF-L scope: hedge open 50%, first partial TP (U-M), cancel-on-long-flat only.
INITIAL_P1HFG_SCOPE = "initial_p1hfg"


def hedge_execution_scope() -> str:
    raw = os.environ.get("HLM_HEDGE_EXECUTION_SCOPE", "").strip()
    if raw:
        return raw
    if os.environ.get("HLM_HEDGE_EXECUTION_ENABLED", "").strip() == "1":
        return INITIAL_P1HFG_SCOPE
    return ""


def hedge_scope_is_initial_p1hfg_only() -> bool:
    return hedge_execution_scope() == INITIAL_P1HFG_SCOPE


def hedge_worker_legacy_dependent_writes_allowed() -> bool:
    """Deferred lines, dynamic full exit sync, initial long TP completion."""
    if hedge_scope_is_initial_p1hfg_only():
        return False
    return True


def hedge_deferred_line_action_allowed(action: str) -> bool:
    """Block re-hedge / close-rest / combined paths while initial scope active."""
    if not hedge_scope_is_initial_p1hfg_only():
        return True
    blocked = frozenset(
        {
            "re_hedge_50",
            "hedge_close_rest",
            "combined_tp",
            "emergency_exit",
            "initial_long_tp",
        }
    )
    return str(action or "") not in blocked


def hedge_scope_allows_automatic_rehedge() -> bool:
    """Worker-driven re-hedge (gated by HLM_REHEDGE_EXECUTION_ENABLED) under initial_p1hfg."""
    if not hedge_scope_is_initial_p1hfg_only():
        return True
    try:
        from .hlm_live_rehedge_gate_v1 import rehedge_execution_enabled

        return rehedge_execution_enabled()
    except Exception:
        return False