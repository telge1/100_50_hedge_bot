"""Bind Re-Hedge conditional order into order_map after create."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .hlm_hedge_lifecycle_v1 import REHEDGE_ACTIVE, REHEDGE_FILLED
from .hlm_hedge_schema_v1 import EXECUTION_STATUS_ACTIVE
from .hlm_live_partial_tp_bind_v1 import fetch_open_order_rows
from .hlm_live_rehedge_gate_v1 import RE_HEDGE_REAL_KIND

_REHEDGE_LC_PERSIST_KEYS = (
    "rehedge_order_id",
    "rehedge_order_link_id",
    "rehedge_state",
    "rehedge_submitted_qty",
    "rehedge_submitted_trigger",
)


def _persist_authoritative_rehedge_binding(
    session_doc: dict[str, Any],
    *,
    live_line_ref: str,
) -> dict[str, Any]:
    """Durable order_map + re-hedge lifecycle fields after confirmed bind (read-modify-write)."""
    sym = str(session_doc.get("symbol") or "").upper()
    sid = str(session_doc.get("live_setup_id") or "")
    ref = str(live_line_ref or "").strip()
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
    lc_patch = {k: lc_src[k] for k in _REHEDGE_LC_PERSIST_KEYS if k in lc_src}
    if lc_patch.get("rehedge_state") not in (REHEDGE_ACTIVE, REHEDGE_FILLED):
        return {"ok": False, "persisted": False, "reason": "rehedge_not_active"}
    row_snapshot = dict(row)

    def mutator(doc: dict[str, Any]) -> None:
        from .hlm_live_real_store_v1 import merge_session_doc_patch

        merge_session_doc_patch(doc, {"order_map": {ref: row_snapshot}})
        existing_lc = dict(doc.get("hedge_lifecycle_p1hfg") or {})
        patch = dict(lc_patch)
        stored_oid = str(existing_lc.get("rehedge_order_id") or "").strip()
        if (
            str(existing_lc.get("rehedge_state") or "") == REHEDGE_FILLED
            and stored_oid == oid
        ):
            patch.pop("rehedge_state", None)
        if patch:
            existing_lc.update(patch)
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


def bind_rehedge_after_create(
    *,
    session_doc: dict[str, Any],
    preview: dict[str, Any] | None,
    live_line_ref: str,
    line: dict[str, Any],
    expected_qty: Decimal,
    expected_trigger: Decimal,
    executor: Any | None,
    symbol: str,
    open_orders_before: list[dict[str, Any]] | None = None,
    workspace: Any | None = None,
    prepared_order_link_id: str = "",
    trade_generation: int | None = None,
) -> dict[str, Any]:
    sym = symbol.upper()
    before = list(open_orders_before or [])
    if not before and executor is not None:
        before = fetch_open_order_rows(executor, symbol=sym)
    after = fetch_open_order_rows(executor, symbol=sym) if executor is not None else []
    resolved = _resolve_new_rehedge_order(
        symbol=sym,
        open_orders_before=before,
        open_orders_after=after,
        expected_qty=expected_qty,
        expected_trigger=expected_trigger,
        order_link_id=str((line or {}).get("order_link_id") or ""),
    )
    if not resolved.get("ok"):
        lc = dict(session_doc.get("hedge_lifecycle_p1hfg") or {})
        lc.setdefault("blockers", []).append(str(resolved.get("reason") or "rehedge_order_unresolved"))
        session_doc["hedge_lifecycle_p1hfg"] = lc
        return {**resolved, "bound": False}

    gen = int(session_doc.get("entry_order_link_generation") or 1)
    oid = str(resolved["order_id"])
    prepared_link = str(prepared_order_link_id or (line or {}).get("order_link_id") or "").strip()
    resolved_link = str(resolved.get("order_link_id") or "").strip()
    omap = dict(session_doc.get("order_map") or {})
    mapped: dict[str, Any] = {
        "order_id": oid,
        "order_link_id": resolved.get("order_link_id"),
        "confirmed_trigger_price": resolved.get("trigger_price"),
        "hedge_action": "re_hedge_50",
        "drawing_id": str(line.get("sim_drawing_id") or ""),
        "generation": gen,
        "chart_kind": RE_HEDGE_REAL_KIND,
        "rehedge_qty": resolved.get("qty"),
    }
    if (
        trade_generation is not None
        and prepared_link
        and resolved_link == prepared_link
        and oid == str(resolved["order_id"])
    ):
        mapped["trade_generation"] = int(trade_generation)
    omap[live_line_ref] = mapped
    session_doc["order_map"] = omap
    lc = dict(session_doc.get("hedge_lifecycle_p1hfg") or {})
    prior_oid = str(lc.get("rehedge_order_id") or "").strip()
    prior_state = str(lc.get("rehedge_state") or "")
    lc["rehedge_order_id"] = oid
    lc["rehedge_submitted_qty"] = str(resolved.get("qty") or format(expected_qty, "f"))
    lc["rehedge_submitted_trigger"] = resolved.get("trigger_price") or format(expected_trigger, "f")
    if resolved.get("order_link_id"):
        lc["rehedge_order_link_id"] = resolved["order_link_id"]
    if prior_state == REHEDGE_FILLED and prior_oid and prior_oid == oid:
        lc["rehedge_state"] = REHEDGE_FILLED
    else:
        lc["rehedge_state"] = REHEDGE_ACTIVE
    session_doc["hedge_lifecycle_p1hfg"] = lc
    drawing_sync: dict[str, Any] = {"ok": False, "skipped": "no_preview_line"}
    dup_purge: dict[str, Any] = {"ok": False, "skipped": "no_workspace"}
    if preview and line:
        from .hlm_live_real_chart_order_adapter_v1 import (
            remove_duplicate_draft_hedge_drawings,
            resolve_chart_workspace,
            sync_automatic_real_chart_binding,
        )

        ws = workspace if workspace is not None else resolve_chart_workspace()
        drawing_sync = sync_automatic_real_chart_binding(
            preview=preview,
            line=line,
            resolved=resolved,
            workspace=ws,
            hlm_exit_kind=RE_HEDGE_REAL_KIND,
        )
        sim_id = str(line.get("sim_drawing_id") or "")
        sym_u = str(session_doc.get("symbol") or preview.get("symbol") or symbol or "").upper()
        dup_purge = remove_duplicate_draft_hedge_drawings(
            ws,
            symbol=sym_u,
            bound_drawing_id=sim_id,
            hedge_action="re_hedge_50",
        )
        line["exchange_status"] = EXECUTION_STATUS_ACTIVE
        preview["revision"] = int(preview.get("revision") or 0) + 1
        try:
            from .hlm_live_store_v1 import resolve_live_preview_dir, save_preview

            sid = str(session_doc.get("live_setup_id") or preview.get("live_setup_id") or "")
            if sym_u and sid:
                save_preview(preview, root=resolve_live_preview_dir())
        except Exception:
            pass
    persist_out = _persist_authoritative_rehedge_binding(session_doc, live_line_ref=live_line_ref)
    return {
        **resolved,
        "bound": True,
        "live_line_ref": live_line_ref,
        "drawing_sync": drawing_sync,
        "duplicate_draft_purge": dup_purge,
        "authoritative_binding_persist": persist_out,
    }


def _resolve_new_rehedge_order(
    *,
    symbol: str,
    open_orders_before: list[dict[str, Any]],
    open_orders_after: list[dict[str, Any]],
    expected_qty: Decimal,
    expected_trigger: Decimal,
    order_link_id: str,
) -> dict[str, Any]:
    before_ids = {str(r.get("orderId") or "") for r in open_orders_before}
    link = str(order_link_id or "").strip()
    for row in open_orders_after:
        oid = str(row.get("orderId") or row.get("order_id") or "")
        if not oid:
            continue
        rlink = str(row.get("orderLinkId") or row.get("order_link_id") or "")
        if link and rlink == link:
            return _row_to_resolved(symbol, row, expected_qty, expected_trigger)
        if oid not in before_ids and str(row.get("side") or "") == "Sell":
            if row.get("reduceOnly") not in (True, "true", "True", 1):
                return _row_to_resolved(symbol, row, expected_qty, expected_trigger)
    return {"ok": False, "reason": "rehedge_order_not_found_in_open_book"}


def _row_to_resolved(
    symbol: str,
    row: dict[str, Any],
    expected_qty: Decimal,
    expected_trigger: Decimal,
) -> dict[str, Any]:
    from .hlm_instrument_precision_v1 import round_trade_price

    trig_raw = row.get("triggerPrice") or row.get("trigger_price") or format(expected_trigger, "f")
    try:
        trig = format(round_trade_price(symbol.upper(), Decimal(str(trig_raw))), "f")
    except Exception:
        trig = str(trig_raw)
    qty = str(row.get("qty") or format(expected_qty, "f"))
    return {
        "ok": True,
        "order_id": str(row.get("orderId") or row.get("order_id") or ""),
        "order_link_id": row.get("orderLinkId") or row.get("order_link_id"),
        "trigger_price": trig,
        "qty": qty,
    }