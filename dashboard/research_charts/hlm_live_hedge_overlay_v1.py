"""REAL hedge conditional chart overlay (draggable, order-bound)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .hlm_exit_overlays_v1 import overlay_id


def build_real_hedge_open_overlay(
    *,
    symbol: str,
    setup_id: str,
    session: dict[str, Any],
    preview: dict[str, Any] | None,
) -> dict[str, Any] | None:
    lc = dict(session.get("hedge_lifecycle_p1hfg") or {})
    state = str(lc.get("hedge_state") or "")
    from .hlm_hedge_lifecycle_v1 import HEDGE_FILLED, HEDGE_PARTIALLY_FILLED
    from hlm.core.state_machine.lifecycle_merge import TERMINAL_HEDGE

    if state in (HEDGE_FILLED, HEDGE_PARTIALLY_FILLED) or state in TERMINAL_HEDGE:
        return None
    if state not in ("HEDGE_PENDING_TRIGGER", "HEDGE_SUBMITTING", "HEDGE_UNKNOWN"):
        if not lc.get("hedge_order_id"):
            return None

    from .hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF

    lc_oid = str(lc.get("hedge_order_id") or "")
    live_line_ref = None
    mapped: dict[str, Any] | None = None
    for ref, row in (session.get("order_map") or {}).items():
        if ref == LIVE_ENTRY_REF:
            continue
        if row.get("order_id"):
            live_line_ref = ref
            mapped = dict(row)
            break
    for line in (preview or {}).get("action_lines") or []:
        if str(line.get("hedge_action") or "") not in ("hedge_open_50", "re_hedge_50"):
            continue
        ref = str(line.get("live_line_ref") or "")
        ex_oid = str(line.get("exchange_order_id") or "")
        if mapped and ref and live_line_ref == ref:
            break
        if lc_oid and (ex_oid == lc_oid or not mapped):
            live_line_ref = ref or live_line_ref
            mapped = {
                "order_id": lc_oid,
                "order_link_id": lc.get("hedge_order_link_id"),
                "confirmed_trigger_price": line.get("trigger_price_exchange"),
                "hedge_action": line.get("hedge_action"),
            }
            break
    if not mapped or not live_line_ref:
        return None

    from .hlm_live_real_projection_v1 import project_hedge_order_for_session

    hedge_proj = project_hedge_order_for_session(session, symbol=symbol)

    trig = (hedge_proj or {}).get("confirmed_trigger_price") or mapped.get("confirmed_trigger_price") or lc.get("hedge_trigger_price")
    if trig is None and preview:
        for line in preview.get("action_lines") or []:
            if str(line.get("live_line_ref") or "") == str(live_line_ref):
                trig = line.get("trigger_price_exchange")
                break
    if trig is None:
        return None
    try:
        px = float(trig)
    except (TypeError, ValueError):
        return None
    if px <= 0:
        return None

    qty: str | None = None
    if hedge_proj and hedge_proj.get("pending_order_qty") not in (None, "", "0"):
        qty = str(hedge_proj["pending_order_qty"])
    cum = lc.get("hedge_cum_filled_qty")
    if cum not in (None, "", "0") and qty is None:
        qty = str(cum)
    if qty is None:
        q = mapped.get("partial_tp_qty") or mapped.get("hedge_qty")
        if q not in (None, ""):
            qty = str(q)
    if qty is None and preview:
        for line in (preview or {}).get("action_lines") or []:
            if str(line.get("live_line_ref") or "") != str(live_line_ref):
                continue
            for po in (preview or {}).get("prepared_orders") or []:
                if po.get("live_line_ref") == live_line_ref:
                    body_q = (po.get("body") or {}).get("qty")
                    if body_q not in (None, ""):
                        qty = str(body_q)
            break
    if qty is None:
        qty = "—"

    sid = setup_id.replace("-live", "") if setup_id.endswith("-live") else setup_id
    coin = symbol.upper().replace("USDT", "")
    exec_st = "REPLACING"
    for line in (preview or {}).get("action_lines") or []:
        if str(line.get("live_line_ref") or "") == str(live_line_ref):
            exec_st = str(line.get("exchange_status") or "ACTIVE")
            break
    if hedge_proj and hedge_proj.get("order_status") not in (None, ""):
        exec_st = str(hedge_proj["order_status"])
    elif hedge_proj and hedge_proj.get("resolution") == "confirmed":
        exec_st = "ACTIVE"
    elif hedge_proj and hedge_proj.get("is_terminal"):
        exec_st = "FILLED"

    from .hlm_live_terminal_order_chart_v1 import hedge_open_order_display_active

    if not hedge_open_order_display_active(
        session, order_display=hedge_proj, execution_status=exec_st
    ):
        return None

    draggable = exec_st not in ("REPLACING", "CANCELLING", "ERROR", "FILLED")
    oid = str(mapped.get("order_id") or lc.get("hedge_order_id") or "")
    label = f"REAL HEDGE STOP | {qty} {coin} @ {trig}"

    return {
        "id": overlay_id(sid, "hedge_open_real"),
        "type": "line",
        "kind": "horizontal",
        "symbol": symbol.upper(),
        "price": px,
        "label_text": label,
        "axis_price_label": str(trig),
        "style": {"color": "#e53935", "width": 2, "line_style": "solid", "opacity": 1.0},
        "metadata": {
            "hlm_system": True,
            "hlm_exit_kind": "hedge_open_real",
            "hedge_action": "hedge_open_50",
            "hedge_setup_id": sid,
            "live_line_ref": live_line_ref,
            "locked": not draggable,
            "draggable": draggable,
            "execution_status": exec_st,
            "exchange_order_id": oid,
            "order_id": oid,
            "order_link_id": mapped.get("order_link_id"),
            "limit_qty": qty,
            "drag_handler": "hedge_open_real" if draggable else None,
        },
        "visible": True,
    }


def append_real_hedge_open_overlay(
    overlays: list[dict[str, Any]],
    *,
    symbol: str,
) -> list[dict[str, Any]]:
    from .hlm_live_gate_v1 import live_preview_enabled
    from .hlm_live_real_store_v1 import load_real_session
    from .hlm_live_store_v1 import load_preview, live_setup_id_from_hedge, resolve_live_preview_dir
    from .hlm_setup_registry_v1 import setup_id_for_symbol

    if not live_preview_enabled():
        return overlays
    sym = str(symbol or "").upper()
    setup = setup_id_for_symbol(sym)
    if not setup:
        return overlays
    live_setup_id = f"{setup}-live"
    sess = load_real_session(sym, live_setup_id)
    if not sess or not sess.get("real_session_active"):
        return overlays
    preview = load_preview(sym, live_setup_id, root=resolve_live_preview_dir())
    row = build_real_hedge_open_overlay(
        symbol=sym,
        setup_id=live_setup_id,
        session=sess,
        preview=preview,
    )
    from .hlm_hedge_overlay_exclusivity_v1 import strip_conflicting_hedge_drawing_overlays
    from .hlm_live_terminal_order_chart_v1 import (
        hedge_open_order_display_active,
        strip_terminal_hedge_action_overlays,
    )

    base_setup = setup if not setup.endswith("-live") else setup.replace("-live", "")
    if not row:
        if not hedge_open_order_display_active(sess):
            return strip_terminal_hedge_action_overlays(
                overlays,
                hedge_action="hedge_open_50",
                hedge_setup_id=base_setup,
            )
        return overlays
    rid = str(row.get("id") or "")
    out = strip_conflicting_hedge_drawing_overlays(
        overlays,
        hedge_setup_id=base_setup,
        session=sess,
        preview=preview,
    )
    out = [o for o in out if str(o.get("id") or "") != rid]
    row = dict(row)
    row["z_order"] = max(int(row.get("z_order") or 0), 58)
    meta = dict(row.get("metadata") or {})
    meta.setdefault("draggable", True)
    meta.setdefault("locked", False)
    row["metadata"] = meta
    out.append(row)
    try:
        from .hlm_execution_trace_obs_v1 import emit_chart_projection

        emit_chart_projection(
            kind="overlay",
            symbol=sym,
            live_setup_id=live_setup_id,
            payload={
                "overlay_kind": "hedge_open",
                "rendered_price": row.get("price"),
                "order_id": (row.get("metadata") or {}).get("order_id"),
                "trade_generation": sess.get("trade_generation"),
                "restore_source": "browser_session_refresh",
            },
        )
    except Exception:
        pass
    return out