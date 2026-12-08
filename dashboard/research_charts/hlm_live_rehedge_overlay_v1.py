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
    lc = dict(session.get("hedge_lifecycle_p1hfg") or {})
    state = str(lc.get("rehedge_state") or "")
    if state not in ("REHEDGE_ACTIVE", "REHEDGE_SUBMITTING", "REHEDGE_UNKNOWN"):
        if not lc.get("rehedge_order_id"):
            return None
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
    from .hlm_hedge_overlay_exclusivity_v1 import rehedge_canonical_on_promoted_drawing

    try:
        from .workspace_session import get_workspace

        promoted_did = rehedge_canonical_on_promoted_drawing(get_workspace(), symbol=sym)
    except Exception:
        promoted_did = None
    if promoted_did:
        try:
            from .hlm_execution_trace_v1 import trace_chart_line_canonical

            oid = ""
            for _ref, mapped in (sess.get("order_map") or {}).items():
                if str((mapped or {}).get("hedge_action") or "") == "re_hedge_50":
                    oid = str((mapped or {}).get("order_id") or "")
                    break
            trace_chart_line_canonical(
                decision="rehedge_skip_exit_overlay",
                drawing_id=promoted_did,
                order_id=oid or None,
                hedge_action="re_hedge_50",
                representation="promoted_drawing",
                duplicate_suppressed=True,
                symbol=sym,
                live_setup_id=live_setup_id,
            )
        except Exception:
            pass
        return overlays
    row = build_real_rehedge_overlay(symbol=sym, setup_id=live_setup_id, session=sess, preview=preview)
    if not row:
        return overlays
    rid = str(row.get("id") or "")
    base = [o for o in overlays if str(o.get("id") or "") != rid]
    from .hlm_hedge_overlay_exclusivity_v1 import real_rehedge_binding

    rh_bind = real_rehedge_binding(sess, preview)
    sim_did = str((rh_bind or {}).get("sim_drawing_id") or "")
    if sim_did:
        base_setup = setup if not setup.endswith("-live") else setup.replace("-live", "")
        for o in list(base):
            meta = o.get("metadata") or {}
            did = str(meta.get("drawing_id") or "")
            oid_line = str(o.get("id") or "")
            if did == sim_did or oid_line == f"{sim_did}:line":
                base = [x for x in base if x is not o]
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
    except Exception:
        pass
    return base + [row]