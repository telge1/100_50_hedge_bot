"""HLM LIVE-P2 — fail-closed gates (preview only, no exchange writes)."""

from __future__ import annotations

import os

from .hlm_exit_execution_gate_v1 import assert_exit_exchange_writes_forbidden
from .hlm_worker_guard_v1 import assert_worker_orders_disabled


class HlmLiveExecutionForbidden(RuntimeError):
    pass


class HlmLivePreviewDisabled(RuntimeError):
    pass


def live_preview_enabled() -> bool:
    return os.environ.get("HLM_LIVE_PREVIEW_ENABLED", "").strip() == "1"


def require_live_preview_enabled() -> None:
    if not live_preview_enabled():
        raise HlmLivePreviewDisabled("HLM_LIVE_PREVIEW_ENABLED=1 required for live preview APIs")


def assert_live_execution_locked() -> None:
    """P2: START and any armed live path remain forbidden."""
    if os.environ.get("HLM_LIVE_ARMED", "").strip() == "1":
        raise HlmLiveExecutionForbidden("HLM_LIVE_ARMED is forbidden in P2")
    if os.environ.get("HLM_EXIT_LIVE_ARMED", "").strip() == "1":
        raise HlmLiveExecutionForbidden("HLM_EXIT_LIVE_ARMED forbidden in P2")
    assert_exit_exchange_writes_forbidden()
    assert_worker_orders_disabled()


def start_blocked_payload(*, symbol: str, setup_id: str, preview_valid: bool) -> dict:
    assert_live_execution_locked()
    return {
        "ok": False,
        "blocked": True,
        "action": "start_real_trading",
        "symbol": symbol.upper(),
        "live_setup_id": setup_id,
        "live_armed": False,
        "execution_locked": True,
        "preview_valid": preview_valid,
        "message": "LIVE execution locked in P2 — preview only",
        "exchange_writes": 0,
    }