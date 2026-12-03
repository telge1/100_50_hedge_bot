"""Symbol-level HLM LIVE guard — tells safety watchdog to preserve hlm-setup:* orders."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any


def _guard_path() -> Path | None:
    raw = os.environ.get("HLM_SYMBOL_GUARD_PATH", "").strip()
    if raw:
        return Path(raw)
    ud = os.environ.get("HLM_DEV_USER_DATA_DIR", "").strip()
    if ud:
        return Path(ud) / "hlm_active_live_symbols.json"
    real = os.environ.get("HLM_LIVE_REAL_EXEC_DATA_DIR", "").strip()
    if real:
        return Path(real) / "hlm_active_live_symbols.json"
    return None


def load_guard_registry() -> dict[str, Any]:
    path = _guard_path()
    if not path or not path.is_file():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def hlm_live_active_for_symbol(symbol: str) -> bool:
    sym = str(symbol or "").upper()
    row = load_guard_registry().get(sym) or {}
    return bool(row.get("live_armed") or row.get("hlm_live_armed"))


def write_guard_symbol(*, symbol: str, setup_id: str, live_armed: bool) -> dict[str, Any]:
    """Persist guard state (used when REAL armed — P6 default keeps live_armed false)."""
    path = _guard_path()
    if not path:
        return {"ok": False, "error": "no_guard_path"}
    path.parent.mkdir(parents=True, exist_ok=True)
    data = load_guard_registry()
    sym = symbol.upper()
    if live_armed:
        data[sym] = {"setup_id": setup_id, "live_armed": True, "hlm_live_armed": True}
    else:
        data.pop(sym, None)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return {"ok": True, "symbol": sym, "live_armed": live_armed, "path": str(path)}