"""REAL Re-Hedge chart overlay — violet, order-bound qty label."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .hlm_exit_overlays_v1 import overlay_id
from .hlm_live_rehedge_gate_v1 import RE_HEDGE_REAL_KIND, rehedge_execution_enabled, rehedge_native_amend_enabled
from .hlm_live_rehedge_qty_v1 import rehedge_pct_of_long
from .hlm_live_rehedge_validation_v1 import find_rehedge_preview_line

REHEDGE_COLOR = "#7e57c2"


def build_real_rehedge_overlay(
    *,
    symbol: str,
    setup_id: str,
    session: dict[str, Any],
    preview: dict[str, Any] | None,
) -> dict[str, Any] | None:
    from .hlm_live_terminal_order_chart_v1 import rehedge_order_display_active

    lc = dict(session.get("hedge_lifecycle_p1hfg") or {})
    if not rehedge_order_display_active(session):
        return None
    state = str(lc.get("rehedge_state") or "")
    rh_line = find_rehedge_preview_line(preview)
    if not rh_line:
        return None
    ref = str(rh_line.get("live_line_ref") or "")
    mapped = dict((session.get("order_map") or {}).get(ref) or {})
    oid = str(mapped.get("order_id") or lc.get("rehedge_order_id") or "").strip()
    trig = mapped.get("confirmed_trigger_price") or lc.get("rehedge_submitted_trigger") or rh_line.get("trigger_price_exchange")
    if trig is None:
        return None
    try:
        px = float(trig)
    except (TypeError, ValueError):
        return None
    if px <= 0:
        return None
    qty_s = str(mapped.get("rehedge_qty") or lc.get("rehedge_submitted_qty") or "—")
    long_hint = Decimal(str(session.get("confirmed_long_qty") or "0"))
    pct = rehedge_pct_of_long(qty=Decimal(str(qty_s) if qty_s != "—" else "0"), long_qty=long_hint)
    pct_label = f"{pct}%" if pct else "—%"
    coin = symbol.upper().replace("USDT", "")
    sid = setup_id.replace("-live", "") if setup_id.endswith("-live") else setup_id
    amend_on = rehedge_native_amend_enabled()
    draggable = amend_on and bool(oid)
    label = f"RE-HEDGE {pct_label} | {qty_s} {coin} @ {trig}"

    return {
        "id": overlay_id(sid, RE_HEDGE_REAL_KIND),
        "type": "line",
        "kind": "horizontal",
        "symbol": symbol.upper(),
        "price": px,
        "label_text": label,
        "axis_price_label": str(trig),
        "style": {"color": REHEDGE_COLOR, "width": 2, "line_style": "solid", "opacity": 1.0},
        "metadata": {
            "hlm_system": True,
            "hlm_exit_kind": RE_HEDGE_REAL_KIND,
            "hedge_action": "re_hedge_50",
            "hedge_setup_id": sid,
            "live_line_ref": ref,
            "locked": not draggable,
            "draggable": draggable,
            "execution_status": "ACTIVE" if oid else "UNRESOLVED",
            "exchange_order_id": oid or None,
            "order_id": oid or None,
            "order_link_id": mapped.get("order_link_id"),
            "limit_qty": qty_s,
            "drag_handler": RE_HEDGE_REAL_KIND if draggable else None,
        },
        "visible": True,
    }


def append_real_rehedge_overlay(
    overlays: list[dict[str, Any]],
    *,
    symbol: str,
) -> list[dict[str, Any]]:
    from .hlm_live_gate_v1 import live_preview_enabled
    from .hlm_live_real_store_v1 import load_real_session
    from .hlm_live_store_v1 import load_preview, resolve_live_preview_dir
    from .hlm_setup_registry_v1 import setup_id_for_symbol

    if not live_preview_enabled() or not rehedge_execution_enabled():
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
    from .hlm_live_preview_strategy_editable_v1 import rehedge_preview_strategy_editable
    from .hlm_live_terminal_order_chart_v1 import strip_terminal_hedge_action_overlays

    base_setup = setup if not setup.endswith("-live") else setup.replace("-live", "")
    row = build_real_rehedge_overlay(symbol=sym, setup_id=live_setup_id, session=sess, preview=preview)
    if not row:
        if rehedge_preview_strategy_editable(sess, preview):
            return overlays
        return strip_terminal_hedge_action_overlays(
            overlays,
            hedge_action="re_hedge_50",
            hedge_setup_id=base_setup,
        )
    from .hlm_hedge_overlay_exclusivity_v1 import real_rehedge_binding, strip_conflicting_rehedge_drawing_overlays

    rh_bind = real_rehedge_binding(sess, preview)
    sim_did = str((rh_bind or {}).get("sim_drawing_id") or "")
    mapped: dict[str, Any] = {}
    if rh_bind and rh_bind.get("live_line_ref"):
        mapped = dict((sess.get("order_map") or {}).get(str(rh_bind["live_line_ref"]) or {}) or {})
    bind_did = sim_did or str(mapped.get("drawing_id") or "")
    if bind_did:
        meta = dict(row.get("metadata") or {})
        meta["drawing_id"] = bind_did
        row = dict(row)
        row["metadata"] = meta
    rid = str(row.get("id") or "")
    base = strip_conflicting_rehedge_drawing_overlays(
        overlays,
        hedge_setup_id=base_setup,
        session=sess,
        preview=preview,
    )
    base = [o for o in base if str(o.get("id") or "") != rid]
    try:
        from .hlm_execution_trace_v1 import trace_chart_line_canonical

        trace_chart_line_canonical(
            decision="real_rehedge_overlay",
            drawing_id=sim_did or None,
            order_id=str((rh_bind or {}).get("order_id") or "") or None,
            hedge_action="re_hedge_50",
            representation="hlm_exit_overlay",
            symbol=sym,
            live_setup_id=live_setup_id,
        )
        from .hlm_execution_trace_obs_v1 import emit_chart_projection

        emit_chart_projection(
            kind="overlay",
            symbol=sym,
            live_setup_id=live_setup_id,
            payload={
                "overlay_kind": "rehedge",
                "rendered_price": row.get("price"),
                "order_id": str((rh_bind or {}).get("order_id") or "") or None,
                "trade_generation": sess.get("trade_generation"),
            },
        )
    except Exception:
        pass
    return base + [row]