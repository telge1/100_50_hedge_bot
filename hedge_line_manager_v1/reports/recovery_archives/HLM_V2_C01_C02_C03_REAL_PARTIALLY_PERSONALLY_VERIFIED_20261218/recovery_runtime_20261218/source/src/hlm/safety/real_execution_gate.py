"""P6 REAL execution gate — dual consent, default fail-closed (no exchange writes)."""

from __future__ import annotations

import os
from typing import Any


class HlmLiveExecutionForbidden(RuntimeError):
    """Raised when REAL Bybit writes are not armed."""


def real_user_armed() -> bool:
    return os.environ.get("HLM_LIVE_USER_REAL_ARMED", "").strip() == "1"


def real_writes_enabled() -> bool:
    return os.environ.get("HLM_LIVE_REAL_WRITES", "").strip() == "1"


def real_execution_armed() -> bool:
    """Both env flags required before any Bybit submit."""
    return real_user_armed() and real_writes_enabled()


def assert_p6_exchange_writes_forbidden() -> None:
    if real_execution_armed():
        return
    raise HlmLiveExecutionForbidden(
        "P6: real Bybit writes disabled — set HLM_LIVE_USER_REAL_ARMED=1 and HLM_LIVE_REAL_WRITES=1"
    )


def start_real_success_payload(
    *,
    symbol: str,
    setup_id: str,
    session: dict[str, Any],
) -> dict[str, Any]:
    writes = int(session.get("actual_exchange_writes") or 0)
    return {
        "ok": True,
        "blocked": False,
        "action": "start_real_trading",
        "symbol": symbol.upper(),
        "live_setup_id": setup_id,
        "execution_locked": False,
        "live_armed": True,
        "real_armed": True,
        "real_session_active": session.get("real_session_active", True),
        "exchange_writes": writes,
        "actual_exchange_writes": writes,
        **{k: v for k, v in session.items() if k not in ("ok",)},
    }


def start_real_blocked_payload(*, symbol: str, setup_id: str, preview_valid: bool, plan: dict | None = None) -> dict[str, Any]:
    return {
        "ok": False,
        "blocked": True,
        "action": "start_real_trading",
        "symbol": symbol.upper(),
        "live_setup_id": setup_id,
        "execution_locked": True,
        "preview_valid": preview_valid,
        "live_armed": False,
        "real_armed": real_execution_armed(),
        "message": "REAL execution locked — preflight + user consent required",
        "execution_plan": plan,
        "exchange_writes": 0,
        "actual_exchange_writes": 0,
    }


__all__ = [
    "HlmLiveExecutionForbidden",
    "assert_p6_exchange_writes_forbidden",
    "real_execution_armed",
    "real_user_armed",
    "real_writes_enabled",
    "start_real_blocked_payload",
    "start_real_success_payload",
]