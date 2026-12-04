"""Structured audit for chart entry limit drag releases (no secrets)."""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def _utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def resolve_drag_audit_dir(default_parent: Path | None = None) -> Path:
    parent = default_parent or Path(__file__).resolve().parent / "user_data"
    raw = os.environ.get("HLM_ENTRY_DRAG_AUDIT_DIR", "").strip()
    path = Path(raw).expanduser().resolve() if raw else parent / "hlm_entry_drag_audit_v1"
    path.mkdir(parents=True, exist_ok=True)
    return path


def append_entry_drag_audit(row: dict[str, Any]) -> dict[str, Any]:
    sym = str(row.get("symbol") or "").upper()
    sid = str(row.get("live_setup_id") or row.get("setup_id") or "").replace("-live", "") + (
        "" if str(row.get("live_setup_id") or "").endswith("-live") else ""
    )
    live_sid = str(row.get("live_setup_id") or "")
    if sym and live_sid and not live_sid.endswith("-live"):
        live_sid = f"{live_sid}-live"
    safe_sym = sym.replace("/", "_") if sym else "UNKNOWN"
    safe_sid = (live_sid or "unknown").replace("/", "_")
    path = resolve_drag_audit_dir() / f"{safe_sym}_{safe_sid}_entry_drag_audit.jsonl"
    payload = {"ts": _utc(), **row}
    from .hlm_test_isolation_v1 import assert_hlm_state_write_allowed

    assert_hlm_state_write_allowed(path)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(payload, sort_keys=False, default=str) + "\n")
    return {"ok": True, "path": str(path)}


def audit_drag_release(
    *,
    symbol: str,
    hedge_setup_id: str,
    live_setup_id: str | None,
    overlay_id: str,
    overlay_role: str,
    handler: str,
    old_confirmed_price: Any,
    requested_price: Any,
    preflight: dict[str, Any] | None = None,
    real_entry: dict[str, Any] | None = None,
    prepared_out: dict[str, Any] | None = None,
    quote_snapshot: dict[str, Any] | None = None,
    order_id: str | None = None,
    success: bool | None = None,
    actual_exchange_writes: int = 0,
    confirmed_exchange_price: Any = None,
    error: str | None = None,
    timing: dict[str, Any] | None = None,
) -> dict[str, Any]:
    pre = preflight or {}
    rea = real_entry or {}
    return append_entry_drag_audit(
        {
            "event_type": "entry_drag_release",
            "symbol": symbol.upper(),
            "hedge_setup_id": hedge_setup_id,
            "live_setup_id": live_setup_id,
            "overlay_id": overlay_id,
            "overlay_role": overlay_role,
            "handler": handler,
            "order_id": order_id or pre.get("order_id") or rea.get("order_id"),
            "old_confirmed_price": old_confirmed_price,
            "requested_price": requested_price,
            "best_bid": (quote_snapshot or pre.get("quote_snapshot") or {}).get("best_bid"),
            "best_ask": (quote_snapshot or pre.get("quote_snapshot") or {}).get("best_ask"),
            "quote_age_sec": (quote_snapshot or pre.get("quote_snapshot") or {}).get("age_sec"),
            "preflight_result": pre.get("reason") or ("ok" if pre.get("ok") else pre.get("error")),
            "confirm_required": bool(pre.get("confirm_required") or rea.get("confirm_required")),
            "execution_stage": rea.get("reason") or prepared_out.get("reason") if prepared_out else rea.get("status"),
            "success": success,
            "actual_exchange_writes": actual_exchange_writes,
            "confirmed_exchange_price": confirmed_exchange_price or rea.get("price"),
            "error": error,
            "prepared_blocked": prepared_out.get("error") if prepared_out else None,
            "timing": timing or rea.get("timing"),
            "rest_reads": (timing or rea.get("timing") or {}).get("rest_reads"),
            "rest_writes": (timing or rea.get("timing") or {}).get("rest_writes"),
            "ack_latency_ms": (timing or rea.get("timing") or {}).get("ack_latency_ms"),
            "price_confirm_latency_ms": (timing or rea.get("timing") or {}).get("price_confirm_latency_ms"),
        }
    )