"""Bind automatic Close Rest order into order_map."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .hlm_hedge_lifecycle_v1 import CLOSE_REST_ACTIVE
from .hlm_live_close_rest_gate_v1 import CLOSE_REST_AUTO_LINE_REF, CLOSE_REST_HEDGE_ACTION
from .hlm_live_close_rest_order_resolve_v1 import resolve_new_close_rest_order
from .hlm_live_partial_tp_bind_v1 import fetch_open_order_rows
from .hlm_live_real_chart_order_adapter_v1 import KIND_HEDGE_CLOSE_REST_REAL

_CLOSE_REST_LC_PERSIST_KEYS = (
    "close_rest_order_id",
    "close_rest_order_link_id",
    "close_rest_state",
    "close_rest_submitted_qty",
)


def _persist_authoritative_close_rest_binding(
    session_doc: dict[str, Any],
    *,
    live_line_ref: str,
) -> dict[str, Any]:
    """Durable order_map + close-rest lifecycle fields after confirmed bind (read-modify-write)."""
    sym = str(session_doc.get("symbol") or "").upper()
    sid = str(session_doc.get("live_setup_id") or "")
    ref = str(live_line_ref or CLOSE_REST_AUTO_LINE_REF).strip()
    if not sym or not sid or not ref:
        return {"ok": False, "persisted": False, "reason": "missing_session_identity"}
    omap = session_doc.get("order_map") if isinstance(session_doc.get("order_map"), dict) else {}
    row = omap.get(ref)
    if not isinstance(row, dict):
        return {"ok": False, "persisted": False, "reason": "missing_order_map_row"}
    oid = str(row.get("order_id") or "").strip()
    if not oid:
        return {"ok": False, "persisted": False, "reason": "missing_confirmed_order_id"}
    lc_src = session_doc.get("hedge_lifecycle_p1hfg")
    lc_src = lc_src if isinstance(lc_src, dict) else {}
    lc_patch = {k: lc_src[k] for k in _CLOSE_REST_LC_PERSIST_KEYS if k in lc_src}
    if lc_patch.get("close_rest_state") != CLOSE_REST_ACTIVE:
        return {"ok": False, "persisted": False, "reason": "close_rest_not_active"}
    row_snapshot = dict(row)

    def mutator(doc: dict[str, Any]) -> None:
        from .hlm_live_real_store_v1 import merge_session_doc_patch

        merge_session_doc_patch(doc, {"order_map": {ref: row_snapshot}})
        if lc_patch:
            existing_lc = dict(doc.get("hedge_lifecycle_p1hfg") or {})
            existing_lc.update(lc_patch)
            doc["hedge_lifecycle_p1hfg"] = existing_lc

    try:
        from .hlm_live_real_store_v1 import HlmSessionRevisionStaleError, mutate_real_session

        mutate_real_session(sym, sid, mutator)
    except HlmSessionRevisionStaleError as exc:
        return {
            "ok": False,
            "persisted": False,
            "reason": "session_revision_stale",
            "error": str(exc),
            "live_line_ref": ref,
            "order_id": oid,
        }
    except Exception as exc:
        return {
            "ok": False,
            "persisted": False,
            "reason": "persist_failed",
            "error": type(exc).__name__,
            "live_line_ref": ref,
            "order_id": oid,
        }
    return {"ok": True, "persisted": True, "live_line_ref": ref, "order_id": oid}


def bind_close_rest_after_create(
    *,
    session_doc: dict[str, Any],
    live_line_ref: str,
    expected_qty: Decimal,
    expected_trigger: Decimal,
    expected_side: str,
    expected_position_idx: int,
    executor: Any | None,
    symbol: str,
    open_orders_before: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    sym = symbol.upper()
    if open_orders_before is None:
        before = fetch_open_order_rows(executor, symbol=sym) if executor is not None else []
    else:
        before = list(open_orders_before)
    after = fetch_open_order_rows(executor, symbol=sym) if executor is not None else []
    resolved = resolve_new_close_rest_order(
        symbol=sym,
        open_orders_before=before,
        open_orders_after=after,
        expected_qty=expected_qty,
        expected_trigger=expected_trigger,
        expected_side=expected_side,
        expected_position_idx=expected_position_idx,
    )
    if not resolved.get("ok"):
        lc = dict(session_doc.get("hedge_lifecycle_p1hfg") or {})
        lc.setdefault("blockers", []).append(str(resolved.get("reason") or "close_rest_order_unresolved"))
        session_doc["hedge_lifecycle_p1hfg"] = lc
        return {**resolved, "bound": False}

    gen = int(session_doc.get("entry_order_link_generation") or 1)
    oid = str(resolved["order_id"])
    omap = dict(session_doc.get("order_map") or {})
    ref = live_line_ref or CLOSE_REST_AUTO_LINE_REF
    omap[ref] = {
        "order_id": oid,
        "order_link_id": resolved.get("order_link_id"),
        "confirmed_trigger_price": resolved.get("trigger_price"),
        "hedge_action": CLOSE_REST_HEDGE_ACTION,
        "generation": gen,
        "chart_kind": KIND_HEDGE_CLOSE_REST_REAL,
        "close_rest_qty": resolved.get("qty"),
    }
    session_doc["order_map"] = omap
    lc = dict(session_doc.get("hedge_lifecycle_p1hfg") or {})
    lc["close_rest_order_id"] = oid
    if resolved.get("order_link_id"):
        lc["close_rest_order_link_id"] = resolved["order_link_id"]
    lc["close_rest_state"] = CLOSE_REST_ACTIVE
    lc["close_rest_submitted_qty"] = str(resolved.get("qty") or format(expected_qty, "f"))
    lc.pop("close_rest_order_unresolved", None)
    session_doc["hedge_lifecycle_p1hfg"] = lc
    persist_out = _persist_authoritative_close_rest_binding(session_doc, live_line_ref=ref)
    return {
        **resolved,
        "bound": True,
        "live_line_ref": ref,
        "authoritative_binding_persist": persist_out,
    }