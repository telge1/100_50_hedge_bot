"""Bind automatic Close Rest order into order_map and REAL chart line."""

from __future__ import annotations

import uuid
from decimal import Decimal
from typing import Any

from .hlm_hedge_schema_v1 import EXECUTION_STATUS_ACTIVE, EXECUTION_STATUS_DRAFT, patch_hlm_overlay_payload
from .hlm_live_close_rest_gate_v1 import CLOSE_REST_AUTO_LINE_REF, CLOSE_REST_HEDGE_ACTION
from .hlm_live_close_rest_order_resolve_v1 import resolve_new_close_rest_order
from .hlm_live_close_rest_overlay_v1 import CLOSE_REST_COLOR
from .hlm_live_partial_tp_bind_v1 import fetch_open_order_rows
from .hlm_live_real_chart_order_adapter_v1 import KIND_HEDGE_CLOSE_REST_REAL


def _find_close_rest_preview_line(preview: dict[str, Any] | None, *, live_line_ref: str) -> dict[str, Any] | None:
    ref = live_line_ref or CLOSE_REST_AUTO_LINE_REF
    for line in (preview or {}).get("action_lines") or []:
        if str(line.get("live_line_ref") or "") == ref:
            return line
        if str(line.get("hedge_action") or "") == CLOSE_REST_HEDGE_ACTION:
            return line
    return None


def _ensure_close_rest_preview_line_and_drawing(
    *,
    preview: dict[str, Any],
    session_doc: dict[str, Any],
    live_line_ref: str,
    expected_trigger: Decimal,
    trigger_direction: str,
    order_link_id: str | None,
    workspace: Any | None,
) -> dict[str, Any]:
    """Materialize turquoise REAL hline + preview row when automatic create has no prior SIM line."""
    from .hlm_live_real_chart_order_adapter_v1 import resolve_chart_workspace

    sym = str(session_doc.get("symbol") or preview.get("symbol") or "").upper()
    ref = live_line_ref or CLOSE_REST_AUTO_LINE_REF
    trig_s = format(expected_trigger, "f")
    line = _find_close_rest_preview_line(preview, live_line_ref=ref)
    if line is None:
        line = {
            "hedge_action": CLOSE_REST_HEDGE_ACTION,
            "live_line_ref": ref,
            "trigger_direction": trigger_direction,
            "trigger_price_exchange": trig_s,
            "trigger_price_raw": trig_s,
            "exchange_status": EXECUTION_STATUS_DRAFT,
        }
        if order_link_id:
            line["order_link_id"] = order_link_id
        preview.setdefault("action_lines", []).append(line)

    ws = workspace if workspace is not None else resolve_chart_workspace()
    if ws is None:
        return {"ok": True, "line": line, "drawing_created": False, "skipped": "no_workspace"}

    sim_id = str(line.get("sim_drawing_id") or "").strip()
    base_setup = str(session_doc.get("live_setup_id") or preview.get("live_setup_id") or "").replace("-live", "")
    if not sim_id:
        try:
            d = ws._trp["make_hline"](symbol=sym, price=float(expected_trigger), created_on_timeframe="5m")
            sim_id = str(d.drawing_id or "")
            if not sim_id:
                sim_id = f"d-cr-{uuid.uuid4().hex[:12]}"
            meta = patch_hlm_overlay_payload(
                {
                    "hedge_schema_version": 1,
                    "hedge_setup_id": base_setup,
                    "hedge_action": CLOSE_REST_HEDGE_ACTION,
                    "owner": "HLM_REAL",
                    "execution_status": EXECUTION_STATUS_DRAFT,
                    "exchange_status": EXECUTION_STATUS_DRAFT,
                    "armed": True,
                    "hlm_exit_kind": KIND_HEDGE_CLOSE_REST_REAL,
                    "live_line_ref": ref,
                    "color": CLOSE_REST_COLOR,
                }
            )
            updated = ws._trp["dc_replace"](d, metadata=meta)
            ws.drawings.update_drawing(updated)
            ws.persist_drawings()
            line["sim_drawing_id"] = str(updated.drawing_id)
            return {"ok": True, "line": line, "drawing_created": True, "drawing_id": line["sim_drawing_id"]}
        except Exception as exc:
            return {"ok": False, "error": str(exc)[:160], "line": line}
    return {"ok": True, "line": line, "drawing_created": False, "drawing_id": sim_id}


def bind_close_rest_after_create(
    *,
    session_doc: dict[str, Any],
    live_line_ref: str,
    expected_qty: Decimal,
    expected_trigger: Decimal,
    executor: Any | None,
    symbol: str,
    open_orders_before: list[dict[str, Any]] | None = None,
    preview: dict[str, Any] | None = None,
    line: dict[str, Any] | None = None,
    trigger_direction: str | None = None,
    order_link_id: str | None = None,
    workspace: Any | None = None,
) -> dict[str, Any]:
    sym = symbol.upper()
    before = list(open_orders_before or [])
    if not before and executor is not None:
        before = fetch_open_order_rows(executor, symbol=sym)
    after = fetch_open_order_rows(executor, symbol=sym) if executor is not None else []
    resolved = resolve_new_close_rest_order(
        symbol=sym,
        open_orders_before=before,
        open_orders_after=after,
        expected_qty=expected_qty,
        expected_trigger=expected_trigger,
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
    lc.pop("close_rest_order_unresolved", None)
    session_doc["hedge_lifecycle_p1hfg"] = lc

    drawing_sync: dict[str, Any] = {"ok": False, "skipped": "no_preview_line"}
    materialize: dict[str, Any] = {"ok": False, "skipped": "no_preview"}
    bound_line = line
    if preview is not None:
        trig_dir = str(trigger_direction or "up")
        link = str(order_link_id or resolved.get("order_link_id") or "")
        materialize = _ensure_close_rest_preview_line_and_drawing(
            preview=preview,
            session_doc=session_doc,
            live_line_ref=ref,
            expected_trigger=expected_trigger,
            trigger_direction=trig_dir,
            order_link_id=link or None,
            workspace=workspace,
        )
        bound_line = materialize.get("line") or bound_line or _find_close_rest_preview_line(preview, live_line_ref=ref)
        if bound_line:
            from .hlm_live_real_chart_order_adapter_v1 import (
                resolve_chart_workspace,
                sync_automatic_real_chart_binding,
            )

            ws = workspace if workspace is not None else resolve_chart_workspace()
            drawing_sync = sync_automatic_real_chart_binding(
                preview=preview,
                line=bound_line,
                resolved=resolved,
                workspace=ws,
                hlm_exit_kind=KIND_HEDGE_CLOSE_REST_REAL,
            )
            bound_line["exchange_status"] = EXECUTION_STATUS_ACTIVE
            preview["revision"] = int(preview.get("revision") or 0) + 1
            try:
                from .hlm_live_store_v1 import resolve_live_preview_dir, save_preview

                sid = str(session_doc.get("live_setup_id") or preview.get("live_setup_id") or "")
                sym_u = str(session_doc.get("symbol") or preview.get("symbol") or symbol or "").upper()
                if sym_u and sid:
                    save_preview(preview, root=resolve_live_preview_dir())
            except Exception:
                pass

    return {
        **resolved,
        "bound": True,
        "live_line_ref": ref,
        "drawing_sync": drawing_sync,
        "materialize": materialize,
    }