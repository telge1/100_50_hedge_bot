"""Append-only REAL execution audit trail (technical verification, not performance stats)."""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any


def _audit_json_default(obj: Any) -> Any:
    if isinstance(obj, Decimal):
        return format(obj, "f")
    raise TypeError(f"Object of type {type(obj).__name__} is not JSON serializable")


def _utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def resolve_audit_dir(default_parent: Path | None = None) -> Path:
    parent = default_parent or Path(__file__).resolve().parent / "user_data"
    raw = os.environ.get("HLM_LIVE_REAL_AUDIT_DIR", "").strip()
    path = Path(raw).expanduser().resolve() if raw else parent / "hlm_live_real_audit_v1"
    path.mkdir(parents=True, exist_ok=True)
    return path


def audit_log_path(*, symbol: str, live_setup_id: str, root: Path | None = None) -> Path:
    sym = symbol.upper().replace("/", "_")
    safe = live_setup_id.replace("/", "_")
    return (root or resolve_audit_dir()) / f"{sym}_{safe}_real_audit.jsonl"


def append_audit_event(
    *,
    symbol: str,
    live_setup_id: str,
    event_type: str,
    payload: dict[str, Any] | None = None,
    root: Path | None = None,
) -> dict[str, Any]:
    """Record one user-protocol field set (partial fields allowed per event)."""
    row: dict[str, Any] = {
        "ts": _utc(),
        "event_type": event_type,
        "symbol": symbol.upper(),
        "live_setup_id": live_setup_id,
    }
    if payload:
        row.update(payload)
    path = audit_log_path(symbol=symbol, live_setup_id=live_setup_id, root=root)
    from .hlm_test_isolation_v1 import assert_hlm_state_write_allowed

    assert_hlm_state_write_allowed(path)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, sort_keys=False, default=_audit_json_default) + "\n")
    return {"ok": True, "path": str(path), "event": row}