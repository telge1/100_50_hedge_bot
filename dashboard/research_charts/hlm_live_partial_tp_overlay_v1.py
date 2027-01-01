"""REAL partial TP (hedge_close_25) chart overlay — orange line, hedge-open baseline."""

from __future__ import annotations

from typing import Any

from .hlm_exit_overlays_v1 import overlay_id
from .hlm_live_partial_tp_amend_gate_v1 import partial_tp_native_amend_enabled
from .hlm_live_real_chart_order_adapter_v1 import KIND_HEDGE_CLOSE_PARTIAL_TP


def _resolve_partial_tp_order_map_row(
    session: dict[str, Any],
    close_ref_hint: str | None,
) -> tuple[str | None, dict[str, Any]]:
    """Authoritative partial-TP row from order_map (preview live_line_ref may lag bind)."""
    order_map = session.get("order_map") or {}
    hint = str(close_ref_hint or "").strip()
    if hint:
        row = order_map.get(hint)
        if isinstance(row, dict):
            action = str(row.get("hedge_action") or "")
            kind = str(row.get("chart_kind") or "")
            if action == "hedge_close_25" or kind == KIND_HEDGE_CLOSE_PARTIAL_TP:
                return hint, dict(row)
    for ref, row in order_map.items():
        if not isinstance(row, dict):
            continue
        action = str(row.get("hedge_action") or "")
        kind = str(row.get("chart_kind") or "")
        if action != "hedge_close_25" and kind != KIND_HEDGE_CLOSE_PARTIAL_TP:
            continue
        oid = str(row.get("order_id") or "").strip()
        if oid:
            return str(ref), dict(row)
    return hint or None, {}


def _close_line_and_bind(
    session: dict[str, Any],
    preview: dict[str, Any] | None,
) -> tuple[dict[str, Any] | None, dict[str, Any] | None, str | None]:
    from .hlm_live_chart_binding_candidate_v1 import resolve_chart_binding_candidate

    close_ref, close_line = resolve_chart_binding_candidate(
        session,
        preview,
        bind_kind="partial_tp",
    )
    close_line = dict(close_line) if close_line else None
    resolved_ref, mapped = _resolve_partial_tp_order_map_row(session, close_ref)
    if resolved_ref:
        close_ref = resolved_ref
    if not close_line and close_ref and mapped:
        close_line = {
            "hedge_action": "hedge_close_25",
            "live_line_ref": close_ref,
            "trigger_price_exchange": mapped.get("confirmed_trigger_price"),
        }
    if not close_ref:
        return None, None, None
    if not mapped:
        mapped = {}
    lc = dict(session.get("hedge_lifecycle_p1hfg") or {})
    oid = str(mapped.get("order_id") or lc.get("tp_order_id") or "").strip()
    if mapped.get("chart_kind") != KIND_HEDGE_CLOSE_PARTIAL_TP and not oid:
        return close_line, None, close_ref
    if not str(mapped.get("order_id") or "").strip() and oid:
        mapped = {
            **mapped,
            "order_id": oid,
            "order_link_id": mapped.get("order_link_id") or lc.get("tp_order_link_id"),
            "confirmed_trigger_price": mapped.get("confirmed_trigger_price")
            or (close_line or {}).get("trigger_price_exchange"),
            "hedge_action": "hedge_close_25",
            "chart_kind": KIND_HEDGE_CLOSE_PARTIAL_TP,
            "partial_tp_qty": mapped.get("partial_tp_qty") or lc.get("tp_submitted_qty"),
        }
    if mapped and not str(mapped.get("chart_kind") or ""):
        mapped["chart_kind"] = KIND_HEDGE_CLOSE_PARTIAL_TP
    return close_line, mapped, close_ref


def _partial_tp_draggable_for_bind(mapped: dict[str, Any] | None) -> bool:
    if not partial_tp_native_amend_enabled():
        return False
    if not mapped:
        return False
    oid = str(mapped.get("order_id") or "").strip()
    if not oid:
        return False
    kind = str(mapped.get("chart_kind") or "")
    if kind and kind != KIND_HEDGE_CLOSE_PARTIAL_TP:
        return False
    return True


def _finalize_partial_tp_overlay_metadata(
    row: dict[str, Any],
    *,
    mapped: dict[str, Any] | None,
    close_ref: str | None,
) -> dict[str, Any]:
    meta = dict(row.get("metadata") or {})
    bind = dict(mapped or {})
    oid = str(bind.get("order_id") or meta.get("order_id") or "").strip()
    did = str(bind.get("drawing_id") or meta.get("drawing_id") or "").strip()
    draggable = _partial_tp_draggable_for_bind(bind if oid else None)
    meta.update(
        {
            "live_line_ref": close_ref or meta.get("live_line_ref"),
            "drawing_id": did or None,
            "exchange_order_id": oid or None,
            "order_id": oid or None,
            "order_link_id": bind.get("order_link_id") or meta.get("order_link_id"),
            "chart_kind": bind.get("chart_kind") or KIND_HEDGE_CLOSE_PARTIAL_TP,
            "draggable": draggable,
            "locked": not draggable,
            "execution_status": meta.get("execution_status") or ("ACTIVE" if oid else "UNRESOLVED"),
            "drag_handler": KIND_HEDGE_CLOSE_PARTIAL_TP if draggable else None,
        }
    )
    out = dict(row)
    out["metadata"] = meta
    return out


def build_real_partial_tp_overlay(
    *,
    symbol: str,
    setup_id: str,
    session: dict[str, Any],
    preview: dict[str, Any] | None,
    bound_ref: str | None = None,
) -> dict[str, Any] | None:
    lc = dict(session.get("hedge_lifecycle_p1hfg") or {})
    if bound_ref is None:
        if not lc.get("tp_ack") and str(lc.get("tp_state") or "") not in ("TP_ACTIVE", "TP_SUBMITTING"):
            return None
        close_line, mapped, close_ref = _close_line_and_bind(session, preview)
    else:
        close_ref = bound_ref
        mapped = dict((session.get("order_map") or {}).get(bound_ref) or {})
        if not mapped.get("order_id"):
            return None
        if (
            mapped.get("hedge_action") != "hedge_close_25"
            and mapped.get("chart_kind") != KIND_HEDGE_CLOSE_PARTIAL_TP
        ):
            return None
        close_line = next(
            (
                line for line in (preview or {}).get("action_lines", [])
                if line.get("live_line_ref") == bound_ref
            ),
            {},
        )
        close_line = dict(close_line)
        close_line.setdefault("live_line_ref", bound_ref)
        close_line.setdefault(
            "trigger_price_exchange",
            mapped.get("confirmed_trigger_price"),
        )
        mapped.setdefault("chart_kind", KIND_HEDGE_CLOSE_PARTIAL_TP)
        mapped["drawing_id"] = (
            mapped.get("drawing_id") or close_line.get("sim_drawing_id")
        )
    if not close_line or not close_ref:
        return None
    oid = str((mapped or {}).get("order_id") or lc.get("tp_order_id") or "")
    from .hlm_live_real_projection_v1 import project_owned_order_display
    from .hlm_live_terminal_order_chart_v1 import partial_tp_order_display_active

    trig = None
    disp: dict[str, Any] | None = None
    if oid:
        disp = project_owned_order_display(session=session, symbol=symbol.upper(), order_id=oid, mapped=mapped or {})
        if bound_ref is None:
            if not partial_tp_order_display_active(session, order_display=disp):
                return None
        else:
            status = str(
                disp.get("order_status")
                or (mapped or {}).get("exchange_status")
                or ""
            ).upper()
            if disp.get("is_terminal") or status in (
                "FILLED", "CANCELLED", "CANCELED",
                "REJECTED", "DEACTIVATED", "PARTIALLYFILLEDCANCELED",
            ):
                return None
        trig = disp.get("confirmed_trigger_price")
    elif not partial_tp_order_display_active(session, order_display=None):
        return None
    if trig is None and mapped:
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
    did = str((mapped or {}).get("drawing_id") or "")
    draggable = _partial_tp_draggable_for_bind(mapped if oid else None)
    if disp and disp.get("order_qty") not in (None, ""):
        qty = str(disp["order_qty"])
    elif disp and disp.get("pending_order_qty") not in (None, ""):
        qty = str(disp["pending_order_qty"])
    else:
        qty = str(
            (mapped or {}).get("partial_tp_qty")
            or (lc.get("tp_submitted_qty") if bound_ref is None else None)
            or "—"
        )
    exec_st = "ACTIVE"
    if disp:
        if disp.get("is_terminal"):
            exec_st = "FILLED"
        elif disp.get("resolution") == "confirmed":
            exec_st = "ACTIVE"
        elif oid:
            exec_st = "UNRESOLVED"
    coin = symbol.upper().replace("USDT", "")
    sid = setup_id.replace("-live", "") if setup_id.endswith("-live") else setup_id
    label = f"REAL PARTIAL TP | {qty} {coin} @ {trig}"

    row = {
        "id": overlay_id(
            f"{sid}:{close_ref}" if bound_ref is not None else sid,
            KIND_HEDGE_CLOSE_PARTIAL_TP,
        ),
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
            "chart_kind": KIND_HEDGE_CLOSE_PARTIAL_TP,
            "drawing_id": did or None,
            "locked": not draggable,
            "draggable": draggable,
            "execution_status": exec_st if oid else "UNRESOLVED",
            "exchange_order_id": oid or None,
            "order_id": oid or None,
            "order_link_id": (mapped or {}).get("order_link_id"),
            "limit_qty": qty,
            "drag_handler": KIND_HEDGE_CLOSE_PARTIAL_TP if draggable else None,
        },
        "visible": True,
    }
    return _finalize_partial_tp_overlay_metadata(row, mapped=mapped, close_ref=close_ref)


def build_real_partial_tp_overlays(
    *,
    symbol: str,
    setup_id: str,
    session: dict[str, Any],
    preview: dict[str, Any] | None,
) -> list[dict[str, Any]]:
    refs = [
        str(ref)
        for ref, mapped in (session.get("order_map") or {}).items()
        if isinstance(mapped, dict)
        and mapped.get("order_id")
        and (
            mapped.get("hedge_action") == "hedge_close_25"
            or mapped.get("chart_kind") == KIND_HEDGE_CLOSE_PARTIAL_TP
        )
    ]
    if not refs:
        row = build_real_partial_tp_overlay(
            symbol=symbol,
            setup_id=setup_id,
            session=session,
            preview=preview,
        )
        return [row] if row else []

    rows = []
    for ref in refs:
        row = build_real_partial_tp_overlay(
            symbol=symbol,
            setup_id=setup_id,
            session=session,
            preview=preview,
            bound_ref=ref,
        )
        if row:
            rows.append(row)
    return rows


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
        if kind == KIND_HEDGE_CLOSE_PARTIAL_TP and str(o.get("id") or "").startswith("hlm-exit:"):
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
    from .hlm_live_preview_strategy_editable_v1 import partial_tp_preview_strategy_editable
    from .hlm_live_terminal_order_chart_v1 import strip_terminal_hedge_action_overlays

    base_setup = setup if not setup.endswith("-live") else setup.replace("-live", "")
    # P283_BEGIN
    try:
        from .hlm_execution_trace_obs_v1 import emit_partial_tp_diagnostic
        emit_partial_tp_diagnostic('partial_tp_producer_input', symbol=sym, rows=overlays, session=sess, preview=preview)
    except Exception:
        pass  # Passive diagnostics only.
    # P283_END
    rows = build_real_partial_tp_overlays(
        symbol=sym,
        setup_id=live_setup_id,
        session=sess,
        preview=preview,
    )
    # P283_BEGIN
    try:
        from .hlm_execution_trace_obs_v1 import emit_partial_tp_diagnostic
        emit_partial_tp_diagnostic('partial_tp_producer_created', symbol=sym, rows=rows, session=sess, preview=preview, force=True)
    except Exception:
        pass  # Passive diagnostics only.
    # P283_END
    if not rows:
        if partial_tp_preview_strategy_editable(sess, preview):
            return overlays
        return strip_terminal_hedge_action_overlays(
            overlays,
            hedge_action="hedge_close_25",
            hedge_setup_id=base_setup,
        )
    from .hlm_hedge_overlay_exclusivity_v1 import strip_conflicting_partial_tp_drawing_overlays

    base = strip_conflicting_partial_tp_drawing_overlays(
        overlays,
        hedge_setup_id=base_setup,
        session=sess,
        preview=preview,
    )
    # P283_BEGIN
    try:
        from .hlm_execution_trace_obs_v1 import emit_partial_tp_diagnostic
        emit_partial_tp_diagnostic('after_existing_drawing_exclusivity', symbol=sym, rows=base, session=sess, preview=preview, force=True)
    except Exception:
        pass  # Passive diagnostics only.
    # P283_END
    base = [
        o for o in base
        if not (
            (o.get("metadata") or {}).get("hlm_exit_kind")
            == KIND_HEDGE_CLOSE_PARTIAL_TP
            and (o.get("metadata") or {}).get("hedge_setup_id")
            == base_setup
        )
    ]
    # P283_BEGIN
    try:
        from .hlm_execution_trace_obs_v1 import emit_partial_tp_diagnostic
        emit_partial_tp_diagnostic('after_existing_kind_filter', symbol=sym, rows=base, session=sess, preview=preview, force=True)
    except Exception:
        pass  # Passive diagnostics only.
    # P283_END
    for row in rows:
        meta = row.get("metadata") or {}
        bind_did = str(meta.get("drawing_id") or "")
        rid = str(row.get("id") or "")
        base = strip_sim_partial_tp_overlays(
            base, bound_drawing_id=bind_did or None
        )
        prior = sum(1 for o in base if str(o.get("id") or "") == rid)
        base = [o for o in base if str(o.get("id") or "") != rid]
        try:
            from .hlm_execution_trace_v1 import trace_chart_line_canonical

            trace_chart_line_canonical(
                decision="real_partial_tp_overlay",
                drawing_id=bind_did or None,
                order_id=str(meta.get("order_id") or "") or None,
                hedge_action="hedge_close_25",
                representation="hlm_exit_overlay",
                duplicate_suppressed=bool(bind_did),
                symbol=sym,
                live_setup_id=live_setup_id,
            )
            trace_chart_line_canonical(
                decision="real_partial_tp_overlay_bind",
                drawing_id=bind_did or None,
                order_id=str(meta.get("order_id") or "") or None,
                hedge_action="hedge_close_25",
                representation="hlm_exit_overlay",
                binding_ok=bool(meta.get("order_id")),
                binding_detail={
                    "draggable": meta.get("draggable"),
                    "locked": meta.get("locked"),
                    "live_line_ref": meta.get("live_line_ref"),
                    "prior_duplicate_canonical_count": prior,
                },
                symbol=sym,
                live_setup_id=live_setup_id,
            )
            from .hlm_execution_trace_obs_v1 import emit_chart_projection

            emit_chart_projection(
                kind="overlay",
                symbol=sym,
                live_setup_id=live_setup_id,
                payload={
                    "overlay_kind": "partial_tp",
                    "rendered_price": row.get("price"),
                    "order_id": str(meta.get("order_id") or "") or None,
                    "trade_generation": sess.get("trade_generation"),
                },
            )
        except Exception:
            pass
        base.append(row)
        # P283_BEGIN
        try:
            from .hlm_execution_trace_obs_v1 import emit_partial_tp_diagnostic
            emit_partial_tp_diagnostic('partial_tp_canonical_append', symbol=sym, rows=base, session=sess, preview=preview, force=True, appended_overlay_id=rid, appended_drawing_id=bind_did)
        except Exception:
            pass  # Passive diagnostics only.
        # P283_END
    # P283_BEGIN
    try:
        from .hlm_execution_trace_obs_v1 import emit_partial_tp_diagnostic
        emit_partial_tp_diagnostic(
            "partial_tp_producer_output",
            symbol=sym,
            rows=base,
            session=sess,
            preview=preview,
            force=True,
        )
    except Exception:
        pass  # Passive diagnostics only.
    # P283_END
    return base