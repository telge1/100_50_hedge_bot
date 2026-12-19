"""REAL Close Rest chart overlay — turquoise, automatic bind (no SIM line required)."""

from __future__ import annotations

from typing import Any

from .hlm_exit_overlays_v1 import overlay_id
from .hlm_live_close_rest_gate_v1 import CLOSE_REST_AUTO_LINE_REF, close_rest_native_amend_enabled
from .hlm_live_real_chart_order_adapter_v1 import KIND_HEDGE_CLOSE_REST_REAL

CLOSE_REST_COLOR = "#26c6da"


def build_real_close_rest_overlay(
    *,
    symbol: str,
    setup_id: str,
    session: dict[str, Any],
) -> dict[str, Any] | None:
    from .hlm_live_terminal_order_chart_v1 import close_rest_order_display_active

    lc = dict(session.get("hedge_lifecycle_p1hfg") or {})
    if not close_rest_order_display_active(session):
        return None
    ref = CLOSE_REST_AUTO_LINE_REF
    mapped = dict((session.get("order_map") or {}).get(ref) or {})
    oid = str(mapped.get("order_id") or lc.get("close_rest_order_id") or "").strip()
    trig = mapped.get("confirmed_trigger_price") or lc.get("close_rest_submitted_trigger")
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
    draggable = amend_on and bool(oid)
    label = f"CLOSE REST | {qty} {coin} @ {trig}"

    return {
        "id": overlay_id(sid, KIND_HEDGE_CLOSE_REST_REAL),
        "type": "line",
        "kind": "horizontal",
        "symbol": symbol.upper(),
        "price": px,
        "label_text": label,
        "axis_price_label": str(trig),
        "style": {"color": CLOSE_REST_COLOR, "width": 2, "line_style": "solid", "opacity": 1.0},
        "metadata": {
            "hlm_system": True,
            "hlm_exit_kind": KIND_HEDGE_CLOSE_REST_REAL,
            "hedge_action": "hedge_close_rest",
            "hedge_setup_id": sid,
            "live_line_ref": ref,
            "locked": not draggable,
            "draggable": draggable,
            "execution_status": "ACTIVE" if oid else "UNRESOLVED",
            "exchange_order_id": oid or None,
            "order_id": oid or None,
            "order_link_id": mapped.get("order_link_id"),
            "limit_qty": qty,
            "drag_handler": KIND_HEDGE_CLOSE_REST_REAL if draggable else None,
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
    from .hlm_live_terminal_order_chart_v1 import (
        close_rest_order_display_active,
        strip_terminal_hedge_action_overlays,
    )

    base_setup = setup if not setup.endswith("-live") else setup.replace("-live", "")
    row = build_real_close_rest_overlay(symbol=sym, setup_id=live_setup_id, session=sess)
    if not row:
        if not close_rest_order_display_active(sess):
            return strip_terminal_hedge_action_overlays(
                overlays,
                hedge_action="hedge_close_rest",
                hedge_setup_id=base_setup,
            )
        return overlays
    rid = str(row.get("id") or "")
    base = [o for o in overlays if str(o.get("id") or "") != rid]
    return base + [row]