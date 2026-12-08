"""REAL partial TP (hedge_close_25) chart overlay — orange line, hedge-open baseline."""

from __future__ import annotations

from typing import Any

from .hlm_exit_overlays_v1 import overlay_id
from .hlm_live_partial_tp_amend_gate_v1 import partial_tp_native_amend_enabled
from .hlm_live_real_chart_order_adapter_v1 import KIND_HEDGE_CLOSE_PARTIAL_TP


def _close_line_and_bind(
    session: dict[str, Any],
    preview: dict[str, Any] | None,
) -> tuple[dict[str, Any] | None, dict[str, Any] | None, str | None]:
    close_line: dict[str, Any] | None = None
    close_ref: str | None = None
    for line in (preview or {}).get("action_lines") or []:
        if str(line.get("hedge_action") or "") == "hedge_close_25":
            close_line = dict(line)
            close_ref = str(line.get("live_line_ref") or "")
            break
    if not close_ref:
        return None, None, None
    mapped = dict((session.get("order_map") or {}).get(close_ref) or {})
    lc = dict(session.get("hedge_lifecycle_p1hfg") or {})
    oid = str(mapped.get("order_id") or lc.get("tp_order_id") or "").strip()
    if mapped.get("chart_kind") != KIND_HEDGE_CLOSE_PARTIAL_TP and not oid:
        return close_line, None, close_ref
    if not mapped and oid:
        mapped = {
            "order_id": oid,
            "order_link_id": lc.get("tp_order_link_id"),
            "confirmed_trigger_price": close_line.get("trigger_price_exchange"),
            "hedge_action": "hedge_close_25",
            "chart_kind": KIND_HEDGE_CLOSE_PARTIAL_TP,
            "partial_tp_qty": lc.get("tp_submitted_qty"),
        }
    return close_line, mapped, close_ref


def build_real_partial_tp_overlay(
    *,
    symbol: str,
    setup_id: str,
    session: dict[str, Any],
    preview: dict[str, Any] | None,
) -> dict[str, Any] | None:
    lc = dict(session.get("hedge_lifecycle_p1hfg") or {})
    if not lc.get("tp_ack") and str(lc.get("tp_state") or "") not in ("TP_ACTIVE", "TP_SUBMITTING"):
        return None
    close_line, mapped, close_ref = _close_line_and_bind(session, preview)
    if not close_line or not close_ref:
        return None
    trig = None
    if mapped:
        trig = mapped.get("confirmed_trigger_price")
    if trig is None:
        trig = close_line.get("trigger_price_exchange")
    if trig is None:
        return None
    try:
        px = float(trig)
    except (TypeError, ValueError):
        return None
    if px <= 0:
        return None
    oid = str((mapped or {}).get("order_id") or "")
    amend_on = partial_tp_native_amend_enabled()
    draggable = amend_on and bool(oid)
    qty = str((mapped or {}).get("partial_tp_qty") or lc.get("tp_submitted_qty") or "—")
    coin = symbol.upper().replace("USDT", "")
    sid = setup_id.replace("-live", "") if setup_id.endswith("-live") else setup_id
    label = f"REAL PARTIAL TP | {qty} {coin} @ {trig}"

    return {
        "id": overlay_id(sid, KIND_HEDGE_CLOSE_PARTIAL_TP),
        "type": "line",
        "kind": "horizontal",
        "symbol": symbol.upper(),
        "price": px,
        "label_text": label,
        "axis_price_label": str(trig),
        "style": {"color": "#ff9800", "width": 2, "line_style": "solid", "opacity": 1.0},
        "metadata": {
            "hlm_system": True,
            "hlm_exit_kind": KIND_HEDGE_CLOSE_PARTIAL_TP,
            "hedge_action": "hedge_close_25",
            "hedge_setup_id": sid,
            "live_line_ref": close_ref,
            "locked": not draggable,
            "draggable": draggable,
            "execution_status": "ACTIVE" if oid else "UNRESOLVED",
            "exchange_order_id": oid or None,
            "order_id": oid or None,
            "order_link_id": (mapped or {}).get("order_link_id"),
            "limit_qty": qty,
            "drag_handler": KIND_HEDGE_CLOSE_PARTIAL_TP if draggable else None,
        },
        "visible": True,
    }


def strip_sim_partial_tp_overlays(
    overlays: list[dict[str, Any]],
    *,
    bound_drawing_id: str | None,
) -> list[dict[str, Any]]:
    if not bound_drawing_id:
        return overlays
    did = str(bound_drawing_id)
    out: list[dict[str, Any]] = []
    for o in overlays:
        meta = o.get("metadata") or {}
        action = str(meta.get("hedge_action") or "")
        if action != "hedge_close_25":
            out.append(o)
            continue
        kind = str(meta.get("hlm_exit_kind") or "")
        if kind == KIND_HEDGE_CLOSE_PARTIAL_TP:
            out.append(o)
            continue
        odid = str(meta.get("drawing_id") or o.get("id") or "")
        if odid == did or odid == did + ":line":
            continue
        out.append(o)
    return out


def append_real_partial_tp_overlay(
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
    row = build_real_partial_tp_overlay(
        symbol=sym,
        setup_id=live_setup_id,
        session=sess,
        preview=preview,
    )
    if not row:
        return overlays
    bind_did = str((row.get("metadata") or {}).get("drawing_id") or "")
    _, mapped, _ = _close_line_and_bind(sess, preview)
    if mapped:
        bind_did = bind_did or str(mapped.get("drawing_id") or "")
        meta = dict(row.get("metadata") or {})
        if bind_did:
            meta["drawing_id"] = bind_did
            row = dict(row)
            row["metadata"] = meta
    from .hlm_hedge_overlay_exclusivity_v1 import strip_conflicting_partial_tp_drawing_overlays

    base_setup = setup if not setup.endswith("-live") else setup.replace("-live", "")
    base = strip_sim_partial_tp_overlays(overlays, bound_drawing_id=bind_did or None)
    base = strip_conflicting_partial_tp_drawing_overlays(
        base,
        hedge_setup_id=base_setup,
        session=sess,
        preview=preview,
    )
    rid = str(row.get("id") or "")
    base = [o for o in base if str(o.get("id") or "") != rid]
    try:
        from .hlm_execution_trace_v1 import trace_chart_line_canonical

        trace_chart_line_canonical(
            decision="real_partial_tp_overlay",
            drawing_id=bind_did or None,
            order_id=str((mapped or {}).get("order_id") or (row.get("metadata") or {}).get("order_id") or "") or None,
            hedge_action="hedge_close_25",
            representation="hlm_exit_overlay",
            duplicate_suppressed=bool(bind_did),
            symbol=sym,
            live_setup_id=live_setup_id,
        )
    except Exception:
        pass
    return base + [row]