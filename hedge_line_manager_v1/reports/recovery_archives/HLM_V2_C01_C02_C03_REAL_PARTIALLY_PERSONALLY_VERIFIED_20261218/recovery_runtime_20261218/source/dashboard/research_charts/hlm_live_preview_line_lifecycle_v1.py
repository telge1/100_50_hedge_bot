"""P1D — Preview action lines from chart (no mock execution gate)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .hlm_instrument_precision_v1 import round_trade_price
from .hlm_live_gate_v1 import assert_live_execution_locked
from .hlm_live_store_v1 import new_live_line_ref


def _line_for_drawing(preview: dict[str, Any], drawing_id: str) -> dict[str, Any] | None:
    for row in preview.get("action_lines") or []:
        if str(row.get("sim_drawing_id") or "") == drawing_id:
            return row
    return None


def add_preview_line_from_chart(
    preview: dict[str, Any],
    *,
    sim_drawing_id: str,
    hedge_action: str,
    trigger_price: str,
    trigger_direction: str,
) -> dict[str, Any]:
    """Append one preview line bound to an existing SIM chart drawing (read-only path)."""
    assert_live_execution_locked()
    sym = str(preview.get("symbol") or "").upper()
    did = str(sim_drawing_id or "").strip()
    if not did:
        raise ValueError("sim_drawing_id required")
    existing = _line_for_drawing(preview, did)
    if existing:
        return {"ok": True, "idempotent": True, "line": existing, "preview": preview}
    sid = str(preview.get("live_setup_id") or "")
    from .hlm_live_real_session_v1 import real_session_active

    if not real_session_active(sym, sid):
        ha = str(hedge_action or "").strip()
        filtered = [
            row
            for row in list(preview.get("action_lines") or [])
            if str(row.get("hedge_action") or "") != ha and str(row.get("sim_drawing_id") or "") != did
        ]
        preview["action_lines"] = filtered
    px = round_trade_price(sym, Decimal(str(trigger_price)))
    line = {
        "live_line_ref": new_live_line_ref(),
        "sim_drawing_id": did,
        "hedge_action": hedge_action,
        "trigger_direction": trigger_direction,
        "trigger_price_raw": format(Decimal(str(trigger_price)), "f"),
        "trigger_price_exchange": format(px, "f"),
        "hlm_repeat_pair": False,
        "ownership": "HLM_LIVE_PREVIEW",
    }
    preview.setdefault("action_lines", []).append(line)
    preview["revision"] = int(preview.get("revision") or 0) + 1
    preview["exchange_writes"] = 0
    return {"ok": True, "line": line, "preview_revision": preview["revision"], "preview": preview}


def remove_preview_line_for_drawing(preview: dict[str, Any], *, sim_drawing_id: str) -> dict[str, Any] | None:
    did = str(sim_drawing_id or "")
    for i, row in enumerate(list(preview.get("action_lines") or [])):
        if str(row.get("sim_drawing_id") or "") == did:
            removed = row
            lines = list(preview.get("action_lines") or [])
            lines.pop(i)
            preview["action_lines"] = lines
            preview["revision"] = int(preview.get("revision") or 0) + 1
            return removed
    return None