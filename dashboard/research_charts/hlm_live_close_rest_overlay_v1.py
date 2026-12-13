"""REAL Close Rest chart overlay — turquoise, automatic bind (no SIM line required)."""

from __future__ import annotations

from typing import Any

from .hlm_exit_overlays_v1 import overlay_id
from .hlm_hedge_lifecycle_v1 import (
    CLOSE_REST_CANCELLED,
    CLOSE_REST_FILLED,
    CLOSE_REST_REJECTED,
    CLOSE_REST_TRIGGER_ALREADY_CROSSED,
)
from .hlm_live_close_rest_gate_v1 import CLOSE_REST_AUTO_LINE_REF, close_rest_native_amend_enabled
from .hlm_live_real_chart_order_adapter_v1 import KIND_HEDGE_CLOSE_REST_REAL

CLOSE_REST_COLOR = "#26c6da"


def build_real_close_rest_overlay(
    *,
    symbol: str,
    setup_id: str,
    session: dict[str, Any],
) -> dict[str, Any] | None:
    from .hlm_live_close_rest_projection_v1 import build_close_rest_visibility

    lc = dict(session.get("hedge_lifecycle_p1hfg") or {})
    state = str(lc.get("close_rest_state") or "")
    if lc.get("close_rest_done") or state in (CLOSE_REST_FILLED, CLOSE_REST_CANCELLED, CLOSE_REST_REJECTED):
        return None
    ref = CLOSE_REST_AUTO_LINE_REF
    vis = build_close_rest_visibility(session_doc=session, symbol=symbol)
    phase = str(vis.get("phase") or "idle")
    if phase == "terminal":
        return None
    mapped = dict((session.get("order_map") or {}).get(ref) or {})
    oid = str(vis.get("exchange_order_id") or mapped.get("order_id") or lc.get("close_rest_order_id") or "").strip()
    deferred = phase == "deferred" or bool(vis.get("defer_reason"))
    exchange_confirmed = bool(vis.get("exchange_confirmed_active"))
    if phase not in ("deferred", "active", "submitting", "unknown", "eligible_pending_submit") and not oid:
        return None
    trig = vis.get("confirmed_trigger_price") or mapped.get("confirmed_trigger_price") or lc.get("close_rest_submitted_trigger")
    if trig is None:
        return None
    try:
        px = float(trig)
    except (TypeError, ValueError):
        return None
    if px <= 0:
        return None
    qty = str(mapped.get("close_rest_qty") or lc.get("close_rest_submitted_qty") or "—")
    coin = symbol.upper().replace("USDT", "")
    sid = setup_id.replace("-live", "") if setup_id.endswith("-live") else setup_id
    amend_on = close_rest_native_amend_enabled()
    st_cr = str(lc.get("close_rest_state") or "")
    terminal = lc.get("close_rest_done") or st_cr in (
        "CLOSE_REST_FILLED",
        "CLOSE_REST_CANCELLED",
        "CLOSE_REST_REJECTED",
    )
    unknown = st_cr == "CLOSE_REST_UNKNOWN"
    draggable = False
    if not terminal and not unknown:
        if deferred or (not oid and phase in ("deferred", "eligible_pending_submit")):
            draggable = True
        elif oid and exchange_confirmed and amend_on:
            draggable = True
        elif phase == "active" and oid and amend_on:
            draggable = True
    if deferred:
        label = f"CLOSE REST DEFERRED | {qty} {coin} @ {trig}"
        line_style = "dashed"
        opacity = 0.55
        exec_status = "DEFERRED"
    elif exchange_confirmed:
        label = f"CLOSE REST | {qty} {coin} @ {trig}"
        line_style = "solid"
        opacity = 1.0
        exec_status = "ACTIVE"
    elif phase == "submitting" or oid:
        label = f"CLOSE REST PENDING | {qty} {coin} @ {trig}"
        line_style = "dotted"
        opacity = 0.75
        exec_status = "PENDING"
    else:
        label = f"CLOSE REST | {qty} {coin} @ {trig}"
        line_style = "dashed"
        opacity = 0.65
        exec_status = "UNRESOLVED"

    return {
        "id": overlay_id(sid, KIND_HEDGE_CLOSE_REST_REAL),
        "type": "line",
        "kind": "horizontal",
        "symbol": symbol.upper(),
        "price": px,
        "label_text": label,
        "axis_price_label": str(trig),
        "style": {"color": CLOSE_REST_COLOR, "width": 2, "line_style": line_style, "opacity": opacity},
        "metadata": {
            "hlm_system": True,
            "hlm_exit_kind": KIND_HEDGE_CLOSE_REST_REAL,
            "hedge_action": "hedge_close_rest",
            "hedge_setup_id": sid,
            "live_line_ref": ref,
            "locked": not draggable,
            "draggable": draggable,
            "close_rest_deferred": deferred,
            "close_rest_submit_pending": exec_status == "PENDING",
            "exchange_confirmed_active": exchange_confirmed,
            "execution_status": exec_status,
            "exchange_order_id": oid or None,
            "order_id": oid or None,
            "order_link_id": mapped.get("order_link_id"),
            "limit_qty": qty,
            "drag_handler": KIND_HEDGE_CLOSE_REST_REAL if draggable else None,
            "close_rest_operator_draggable": draggable,
        },
        "visible": True,
    }


def append_real_close_rest_overlay(
    overlays: list[dict[str, Any]],
    *,
    symbol: str,
) -> list[dict[str, Any]]:
    from .hlm_live_close_rest_gate_v1 import close_rest_execution_enabled
    from .hlm_live_gate_v1 import live_preview_enabled
    from .hlm_live_real_store_v1 import load_real_session
    from .hlm_setup_registry_v1 import setup_id_for_symbol

    if not live_preview_enabled() or not close_rest_execution_enabled():
        return overlays
    sym = str(symbol or "").upper()
    setup = setup_id_for_symbol(sym)
    if not setup:
        return overlays
    live_setup_id = f"{setup}-live"
    sess = load_real_session(sym, live_setup_id)
    if not sess or not sess.get("real_session_active"):
        return overlays
    row = build_real_close_rest_overlay(symbol=sym, setup_id=live_setup_id, session=sess)
    if not row:
        return overlays
    rid = str(row.get("id") or "")
    base = [o for o in overlays if str(o.get("id") or "") != rid]
    return base + [row]