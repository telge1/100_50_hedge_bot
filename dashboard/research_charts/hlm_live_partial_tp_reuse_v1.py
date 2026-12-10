"""Manual reuse of hedge_close_25 after a prior partial TP fill (same tool, no new subsystem)."""

from __future__ import annotations

import time
from decimal import Decimal
from typing import Any

from .hlm_hedge_lifecycle_v1 import TP_ACTIVE, TP_FILLED, TP_SUBMITTING, merge_lifecycle
from .hlm_central_state_snapshot_v1 import partial_tp_fill_confirmed

HEDGE_CLOSE_25_ACTION = "hedge_close_25"
_PARTIAL_TP_IN_FLIGHT = frozenset({TP_ACTIVE, TP_SUBMITTING, "TP_SUBMITTED"})


def partial_tp_in_flight(lifecycle: dict[str, Any] | None) -> bool:
    return str((lifecycle or {}).get("tp_state") or "") in _PARTIAL_TP_IN_FLIGHT


def partial_tp_manual_reuse_eligible(
    *,
    session_doc: dict[str, Any],
    lifecycle: dict[str, Any] | None = None,
    short_qty: Decimal | None = None,
) -> bool:
    lc = lifecycle if lifecycle is not None else merge_lifecycle(session_doc)
    if not lc.get("first_tp_done"):
        return False
    if not partial_tp_fill_confirmed(session_doc=session_doc, lifecycle=lc):
        return False
    if partial_tp_in_flight(lc):
        return False
    if short_qty is not None and short_qty <= 0:
        return False
    return True


def archive_filled_partial_tp_for_reuse(
    *,
    session_doc: dict[str, Any],
    lifecycle: dict[str, Any],
) -> dict[str, Any]:
    """Release active partial-TP exchange binding after fill; keep fill history for audit."""
    archived: list[dict[str, Any]] = []
    omap = dict(session_doc.get("order_map") or {})
    for ref, row in list(omap.items()):
        if not isinstance(row, dict):
            continue
        if str(row.get("hedge_action") or "") != HEDGE_CLOSE_25_ACTION:
            continue
        oid = str(row.get("order_id") or "").strip()
        if not oid:
            continue
        archived.append(
            {
                "order_id": oid,
                "live_line_ref": ref,
                "partial_tp_qty": row.get("partial_tp_qty"),
                "confirmed_trigger_price": row.get("confirmed_trigger_price"),
                "archived_at": time.time(),
            }
        )
        cleared = dict(row)
        cleared["prior_order_id"] = oid
        cleared.pop("order_id", None)
        cleared.pop("order_link_id", None)
        cleared["exchange_status"] = "FILLED"
        omap[ref] = cleared
    if archived:
        hist = list(session_doc.get("partial_tp_fill_history") or [])
        hist.extend(archived)
        session_doc["partial_tp_fill_history"] = hist[-30:]
        session_doc["order_map"] = omap
    prev_oid = str(lifecycle.get("tp_order_id") or "").strip()
    if prev_oid:
        lifecycle["last_filled_tp_order_id"] = prev_oid
    lifecycle.pop("tp_order_id", None)
    lifecycle.pop("tp_order_link_id", None)
    lifecycle["tp_state"] = TP_FILLED
    lifecycle["tp_ack"] = False
    return {"archived": len(archived), "order_ids": [a["order_id"] for a in archived]}