"""Client-side entry drag attempts (including local blocks) — audit JSONL only."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from .hlm_entry_drag_audit_v1 import resolve_drag_audit_dir


def append_frontend_drag_audit(row: dict[str, Any]) -> dict[str, Any]:
    from .hlm_test_isolation_v1 import assert_hlm_state_write_allowed

    sym = str(row.get("symbol") or "").upper()
    live_sid = str(row.get("live_setup_id") or "unknown").replace("/", "_")
    safe_sym = sym.replace("/", "_") if sym else "UNKNOWN"
    path = resolve_drag_audit_dir() / f"{safe_sym}_{live_sid}_entry_drag_frontend_audit.jsonl"
    payload = {
        "ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "event_type": str(row.get("event_type") or "entry_drag_frontend"),
        **row,
    }
    assert_hlm_state_write_allowed(path)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(payload, sort_keys=False, default=str) + "\n")
    return {"ok": True, "path": str(path)}


def ingest_frontend_drag_audit(body: dict[str, Any]) -> dict[str, Any]:
    """POST body from chart — no exchange interaction."""
    if not isinstance(body, dict):
        return {"ok": False, "error": "body_required"}
    sym = str(body.get("symbol") or "").upper()
    if not sym:
        return {"ok": False, "error": "symbol_required"}
    return append_frontend_drag_audit(
        {
            "symbol": sym,
            "live_setup_id": body.get("live_setup_id"),
            "hedge_setup_id": body.get("hedge_setup_id"),
            "overlay_id": body.get("overlay_id"),
            "overlay_role": body.get("overlay_role"),
            "phase": body.get("phase"),
            "entry_generation": body.get("entry_generation"),
            "handler": body.get("handler"),
            "local_blocker": body.get("local_blocker"),
            "client_dispatch_ms": body.get("client_dispatch_ms"),
            "pointer_down_ms": body.get("pointer_down_ms"),
            "drag_release_ms": body.get("drag_release_ms"),
            "requested_price": body.get("requested_price"),
            "confirmed_price": body.get("confirmed_price"),
            "will_dispatch": body.get("will_dispatch"),
            "overlay_revision": body.get("overlay_revision"),
            "event_type": body.get("event_type"),
            "correlation_id": body.get("correlation_id"),
            "start_click_ms": body.get("start_click_ms"),
            "overlay_visible_ms": body.get("overlay_visible_ms"),
            "overlay_draggable_ms": body.get("overlay_draggable_ms"),
            "http_response_ms": body.get("http_response_ms"),
            "phase": body.get("phase") or body.get("event_type"),
        }
    )