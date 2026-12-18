"""Symbol guard audit helpers (legacy dashboard; not part of V2 OM bridge)."""

from __future__ import annotations

import os
from typing import Any


def symbol_guard_path_configured() -> bool:
    raw = os.environ.get("HLM_SYMBOL_GUARD_PATH", "").strip()
    if raw:
        return True
    ud = os.environ.get("HLM_DEV_USER_DATA_DIR", "").strip()
    if ud:
        return True
    real = os.environ.get("HLM_LIVE_REAL_EXEC_DATA_DIR", "").strip()
    if real:
        return True
    return False


def symbol_guard_audit() -> dict[str, Any]:
    """Document guard state — does not block execution unless HLM_REQUIRE_SYMBOL_GUARD=1."""
    from .hlm_symbol_guard_env_v1 import ensure_symbol_guard_env_defaults, symbol_guard_paths_audit

    paths = symbol_guard_paths_audit()
    from fixed_cycle_hedge_bot.hlm_symbol_execution_guard_v1 import _guard_path

    ensure_symbol_guard_env_defaults()

    path = _guard_path()
    require = os.environ.get("HLM_REQUIRE_SYMBOL_GUARD", "").strip() == "1"
    configured = path is not None
    ok = configured or not require
    return {
        "ok": ok,
        "require_env": require,
        "guard_path": str(path) if path else None,
        "error": None if configured else "no_guard_path",
        "env_paths": paths,
        "note": (
            "Watchdog uses hlm_active_live_symbols.json to avoid cancelling hlm-setup orders "
            "during unrelated bot safety sweeps."
        ),
    }


__all__ = ["symbol_guard_audit", "symbol_guard_path_configured"]