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
    scope = ""
    legacy_worker_writes = True
    observe_only = True
    try:
        from .hlm_autonomous_worker_config_v1 import autonomous_observe_only
        from .hlm_hedge_execution_scope_v1 import hedge_execution_scope, hedge_worker_legacy_dependent_writes_allowed

        scope = hedge_execution_scope()
        legacy_worker_writes = hedge_worker_legacy_dependent_writes_allowed()
        observe_only = autonomous_observe_only()
    except Exception:
        pass
    close_rest_on = False
    close_rest_amend = False
    rehedge_on = False
    rehedge_amend = False
    try:
        from .hlm_live_close_rest_gate_v1 import close_rest_execution_enabled, close_rest_native_amend_enabled

        close_rest_on = close_rest_execution_enabled()
        close_rest_amend = close_rest_native_amend_enabled()
    except Exception:
        pass
    try:
        from .hlm_live_rehedge_gate_v1 import rehedge_execution_enabled, rehedge_native_amend_enabled

        rehedge_on = rehedge_execution_enabled()
        rehedge_amend = rehedge_native_amend_enabled()
    except Exception:
        pass
    return {
        "hedge_execution_enabled": enabled,
        "hedge_execution_writes_allowed": hedge_execution_writes_allowed(),
        "hedge_execution_scope": scope,
        "hedge_worker_legacy_dependent_writes_allowed": legacy_worker_writes,
        "autonomous_observe_only": observe_only,
        "close_rest_execution_enabled": close_rest_on,
        "close_rest_native_amend_enabled": close_rest_amend,
        "rehedge_execution_enabled": rehedge_on,
        "rehedge_native_amend_enabled": rehedge_amend,
        "mock_execution": mock_execution_enabled(),
        "real_user_armed": real_user_armed(),
        "real_writes_enabled": real_writes_enabled(),
        "real_execution_armed": real_execution_armed(),
        "default": "HLM_HEDGE_EXECUTION_ENABLED unset or 0",
    }