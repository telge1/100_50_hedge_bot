"""P1HF-B autonomous worker feature flags (observe/reconcile default)."""

from __future__ import annotations

import os


def autonomous_worker_enabled() -> bool:
    """Background worker for HLM-owned sessions (default on when preview+real armed)."""
    raw = os.environ.get("HLM_AUTONOMOUS_WORKER_ENABLED", "1").strip()
    if raw == "0":
        return False
    return os.environ.get("HLM_LIVE_PREVIEW_ENABLED", "").strip() == "1"


def autonomous_observe_only() -> bool:
    """P1HF-B: no automatic hedge/exchange submits from autonomous path (default on)."""
    return os.environ.get("HLM_AUTONOMOUS_OBSERVE_ONLY", "1").strip() != "0"


def autonomous_reconcile_interval_sec() -> float:
    try:
        return max(5.0, float(os.environ.get("HLM_AUTONOMOUS_RECONCILE_INTERVAL_SEC", "15")))
    except ValueError:
        return 15.0


def autonomous_ws_disconnect_rest_boost() -> bool:
    return os.environ.get("HLM_AUTONOMOUS_WS_DISCONNECT_REST_BOOST", "1").strip() != "0"