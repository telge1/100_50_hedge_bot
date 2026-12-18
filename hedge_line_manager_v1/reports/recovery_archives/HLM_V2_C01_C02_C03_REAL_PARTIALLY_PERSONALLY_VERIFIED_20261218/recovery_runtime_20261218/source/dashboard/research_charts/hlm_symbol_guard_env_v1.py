"""Canonical symbol-guard paths — writer/reader parity for dashboard + watchdogs."""

from __future__ import annotations

import os
from pathlib import Path

from .hlm_live_real_store_v1 import resolve_real_exec_dir


def ensure_symbol_guard_env_defaults() -> Path:
    """Idempotent: pin guard + real_exec dirs when env unset (production dashboard)."""
    exec_dir = resolve_real_exec_dir()
    if not os.environ.get("HLM_LIVE_REAL_EXEC_DATA_DIR", "").strip():
        os.environ["HLM_LIVE_REAL_EXEC_DATA_DIR"] = str(exec_dir)
    guard = exec_dir / "hlm_active_live_symbols.json"
    if not os.environ.get("HLM_SYMBOL_GUARD_PATH", "").strip():
        os.environ["HLM_SYMBOL_GUARD_PATH"] = str(guard)
    if not os.environ.get("HLM_DEV_USER_DATA_DIR", "").strip():
        os.environ["HLM_DEV_USER_DATA_DIR"] = str(exec_dir.parent)
    return guard


def symbol_guard_paths_audit() -> dict[str, object]:
    ensure_symbol_guard_env_defaults()
    from fixed_cycle_hedge_bot.hlm_symbol_execution_guard_v1 import _guard_path

    path = _guard_path()
    return {
        "ok": path is not None,
        "guard_path": str(path) if path else None,
        "hlm_live_real_exec_data_dir": os.environ.get("HLM_LIVE_REAL_EXEC_DATA_DIR"),
        "hlm_symbol_guard_path": os.environ.get("HLM_SYMBOL_GUARD_PATH"),
        "hlm_dev_user_data_dir": os.environ.get("HLM_DEV_USER_DATA_DIR"),
    }