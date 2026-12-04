"""P1HF-G — explicit hedge execution gate (independent of personal REAL entry arming)."""

from __future__ import annotations

import os


def hedge_execution_enabled() -> bool:
    """Default OFF — no automatic hedge open / partial TP writes."""
    return os.environ.get("HLM_HEDGE_EXECUTION_ENABLED", "").strip() == "1"


def hedge_execution_writes_allowed() -> bool:
    """Hedge exchange writes only when gate is on and execution transport is armed (or mock)."""
    if not hedge_execution_enabled():
        return False
    from .hlm_live_gate_v1 import mock_execution_enabled
    from .hlm_live_p6_real_gate_v1 import real_execution_armed

    if mock_execution_enabled():
        return True
    return real_execution_armed()


def hedge_execution_status() -> dict[str, object]:
    from .hlm_live_gate_v1 import mock_execution_enabled
    from .hlm_live_p6_real_gate_v1 import real_execution_armed, real_user_armed, real_writes_enabled

    enabled = hedge_execution_enabled()
    return {
        "hedge_execution_enabled": enabled,
        "hedge_execution_writes_allowed": hedge_execution_writes_allowed(),
        "mock_execution": mock_execution_enabled(),
        "real_user_armed": real_user_armed(),
        "real_writes_enabled": real_writes_enabled(),
        "real_execution_armed": real_execution_armed(),
        "default": "HLM_HEDGE_EXECUTION_ENABLED unset or 0",
    }