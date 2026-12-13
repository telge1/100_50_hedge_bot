"""Assign / clear hedge preview metadata on user hlines."""

from __future__ import annotations

from dataclasses import replace
from decimal import Decimal
from typing import Any

from .hlm_hedge_schema_v1 import (
    ACTION_DISPLAY,
    HlmHedgeValidationError,
    build_hedge_metadata,
    direction_label,
    is_hedge_hline_metadata,
    strip_hedge_metadata,
    validate_hedge_metadata,
)
from .hlm_setup_registry_v1 import get_or_create_setup_id, setup_id_for_symbol


def _require_hline(session: Any, drawing_id: str):
    if drawing_id not in session.drawings:
        raise HlmHedgeValidationError("drawing not found")
    drawing = session.drawings.get_drawing(drawing_id)
    if drawing.drawing_type != "hline":
        raise HlmHedgeValidationError("only horizontal lines support hedge actions")
    return drawing


def assign_hedge_action(
    session: Any,
    *,
    drawing_id: str,
    hedge_action: str,
    trigger_direction: str | None = None,
    drawing_lane: str | None = None,
    assign_body: dict[str, Any] | None = None,
) -> dict[str, Any]:
    from .hlm_perf_v1 import perf_begin, perf_log, perf_span, perf_bybit_calls
    from .hlm_setup_lane_v1 import LANE_LIVE

    assign_body = dict(assign_body or {})
    lane = str(drawing_lane or "sim").strip().lower()
    live_assign_serialized = False
    live_assign_sym = ""
    live_assign_sid = ""
    if lane == LANE_LIVE:
        from .hlm_live_setup_reset_state_v1 import prepared_local_reset_epoch_guard_active
        from .hlm_live_store_v1 import live_setup_id_from_hedge

        peek = session.drawings.get_drawing(drawing_id)
        if peek is None:
            raise HlmHedgeValidationError("drawing not found")
        live_assign_sym = str(peek.symbol or "").upper()
        registry_peek = get_or_create_setup_id(peek.symbol)
        live_assign_sid = live_setup_id_from_hedge(registry_peek)
        live_assign_serialized = prepared_local_reset_epoch_guard_active(live_assign_sym, live_assign_sid)

    def _assign_implementation() -> dict[str, Any]:
        trp = session._trp
        dc_replace = trp["dc_replace"]
        drawing = _require_hline(session, drawing_id)
        sym0 = str(drawing.symbol or "").upper()
        rid = perf_begin(symbol=sym0)
        t_all = perf_span("hlm.assign.total", drawing_id=drawing_id, hedge_action=hedge_action)
        t_all.__enter__()
        registry_id = get_or_create_setup_id(drawing.symbol)
        meta = dict(drawing.metadata or {})
        if not meta.get("hlm_pre_style") and not is_hedge_hline_metadata(meta):
            meta["hlm_pre_style"] = {
                "color": drawing.style.color,
                "width": float(drawing.style.width),
                "line_style": drawing.style.line_style,
            }
        from .hlm_live_drawing_ref_v1 import HLM_LIVE_PREVIEW_OWNERSHIP
        from .hlm_setup_lane_v1 import live_chart_setup_id, sim_chart_setup_id

        if lane == LANE_LIVE:
            stamp_setup = live_chart_setup_id(registry_id)
            meta = build_hedge_metadata(
                hedge_setup_id=stamp_setup,
                hedge_action=hedge_action,
                trigger_direction=trigger_direction,
                preserve=meta,
            )
            meta["owner"] = HLM_LIVE_PREVIEW_OWNERSHIP
            meta["ownership"] = HLM_LIVE_PREVIEW_OWNERSHIP
        else:
            stamp_setup = sim_chart_setup_id(registry_id)
            meta = build_hedge_metadata(
                hedge_setup_id=stamp_setup,
                hedge_action=hedge_action,
                trigger_direction=trigger_direction,
                preserve=meta,
            )
        setup_id = registry_id
        spec = ACTION_DISPLAY[str(hedge_action)]
        style = replace(drawing.style, color=spec["color"], width=max(2.0, float(drawing.style.width)))
        updated = dc_replace(drawing, metadata=meta, style=style)
        session.drawings.update_drawing(updated)
        session._selected_drawing_id = drawing_id
        t_persist = perf_span("hlm.assign.persist")
        t_persist.__enter__()
        session.persist_drawings()
        t_persist.__exit__(None, None, None)
        if hedge_action == "initial_long_tp":
            sym_u = str(drawing.symbol or "").upper()
            for other in session.drawings.get_drawings(sym_u, include_hidden=True):
                if other.drawing_id == drawing_id or other.drawing_type != "hline":
                    continue
                om = dict(other.metadata or {})
                if om.get("hedge_action") == "initial_long_tp":
                    clear_hedge_action(session, drawing_id=other.drawing_id)
            from .hlm_exit_phase_v1 import persist_initial_long_tp

            persist_initial_long_tp(
                hedge_setup_id=setup_id,
                symbol=sym_u,
                price=Decimal(str(drawing.price or "0")),
            )
            try:
                from .hlm_live_initial_long_tp_authority_v1 import apply_authoritative_initial_long_tp_to_preview
                from .hlm_live_store_v1 import load_preview, resolve_live_preview_dir, live_setup_id_from_hedge

                sid = live_setup_id_from_hedge(setup_id)
                prev = load_preview(sym_u, sid, root=resolve_live_preview_dir())
                if prev:
                    apply_authoritative_initial_long_tp_to_preview(session, prev, symbol=sym_u)
                    from .hlm_live_store_v1 import save_preview

                    save_preview(prev, root=resolve_live_preview_dir())
            except Exception:
                pass
        snap = session.snapshot()
        snap["hlm"] = hlm_status(session, symbol=drawing.symbol)
        snap["hlm_assign_perf"] = {
            "request_id": rid,
            "bybit_rest_calls": perf_bybit_calls(),
            "symbol": sym0,
        }
        t_all.__exit__(None, None, None)
        perf_log("hlm.assign.total", t0=t_all.t0, request_id=rid, bybit_rest_calls=perf_bybit_calls())
        return snap

    if live_assign_serialized:
        from .hlm_live_setup_reset_state_v1 import assert_live_setup_reset_epoch
        from .hlm_live_worker_queue_v1 import serialized_setup

        with serialized_setup(live_assign_sym, live_assign_sid, blocking=True) as lock_acquired:
            if not lock_acquired:
                raise HlmHedgeValidationError("hedge assign blocked: setup:serialization_busy")
            assert_live_setup_reset_epoch(
                assign_body, symbol=live_assign_sym, live_setup_id=live_assign_sid
            )
            return _assign_implementation()
    return _assign_implementation()


def clear_hedge_action(session: Any, *, drawing_id: str) -> dict[str, Any]:
    trp = session._trp
    dc_replace = trp["dc_replace"]
    drawing = _require_hline(session, drawing_id)
    meta = dict(drawing.metadata or {})
    cleared_action = str(meta.get("hedge_action") or "")
    pre = meta.get("hlm_pre_style") if isinstance(meta.get("hlm_pre_style"), dict) else None
    meta = strip_hedge_metadata(meta)
    style = drawing.style
    if pre:
        style = replace(
            style,
            color=str(pre.get("color") or style.color),
            width=float(pre.get("width") if pre.get("width") is not None else style.width),
            line_style=str(pre.get("line_style") or style.line_style),
        )
    updated = dc_replace(drawing, metadata=meta, style=style)
    session.drawings.update_drawing(updated)
    session.persist_drawings()
    if cleared_action == "initial_long_tp":
        sym_u = str(drawing.symbol or "").upper()
        setup_id = get_or_create_setup_id(sym_u)
        from .hlm_exit_phase_v1 import clear_initial_long_tp_exit_state

        clear_initial_long_tp_exit_state(hedge_setup_id=setup_id, symbol=sym_u)
    snap = session.snapshot()
    snap["hlm"] = hlm_status(session, symbol=drawing.symbol)
    return snap


_HEDGE_LINE_REAL_OWNERS = frozenset({"HLM_LIVE_PREVIEW", "HLM_LIVE_REAL"})
_HEDGE_LINE_REAL_META_KEYS = frozenset({"live_line_ref", "hlm_live_real_order_id", "hlm_live_prepared_order_id"})


def is_protected_real_hedge_hline(meta: dict[str, Any]) -> bool:
    """REAL / LIVE preview hedge hlines must survive SIM-only reset."""
    from .hlm_drawing_ownership_v1 import HLM_SIM_OWNER, is_hlm_sim_metadata

    owner = str(meta.get("owner") or "").strip()
    if owner == HLM_SIM_OWNER:
        return False
    if is_hlm_sim_metadata(meta) and owner not in _HEDGE_LINE_REAL_OWNERS:
        return False
    if owner in _HEDGE_LINE_REAL_OWNERS:
        return True
    if str(meta.get("ownership") or "").strip() == "HLM_LIVE_PREVIEW":
        return True
    if meta.get("not_live_filled") is False:
        return True
    return any(meta.get(k) for k in _HEDGE_LINE_REAL_META_KEYS)


def should_purge_sim_hedge_hline(meta: dict[str, Any], *, hedge_setup_id: str, symbol: str) -> bool:
    """SIM reset: drop every SIM hedge hline on this symbol (orphan setup_ids included)."""
    del hedge_setup_id  # registry id kept for call-site stability; purge is symbol-scoped
    del symbol
    if not is_hedge_hline_metadata(meta):
        return False
    if is_protected_real_hedge_hline(meta):
        return False
    from .hlm_drawing_ownership_v1 import is_hlm_sim_metadata

    return is_hlm_sim_metadata(meta)


_SAFE_RESET_SETUP_ACTIONS = frozenset(
    {
        "hedge_open_50",
        "hedge_close_25",
        "re_hedge_50",
        "hedge_close_rest",
        "initial_long_tp",
        "combined_tp",
        "emergency_exit",
    }
)
_UNRESOLVED_EXCHANGE_HLINE_STATUSES = frozenset(
    {"ACTIVE", "SUBMITTING", "PENDING", "REPLACING", "PARTIALLY_FILLED", "NEW", "UNTRIGGERED"}
)
_EXCHANGE_ORDER_ID_META_KEYS = (
    "hlm_exchange_order_id",
    "exchange_order_id",
    "hlm_live_real_order_id",
    "hlm_live_prepared_order_id",
)


def _drawing_has_exchange_order_identity(meta: dict[str, Any]) -> bool:
    return any(str(meta.get(key) or "").strip() for key in _EXCHANGE_ORDER_ID_META_KEYS)


def has_unresolved_exchange_hedge_binding(
    meta: dict[str, Any],
    *,
    flat_gate: dict[str, Any] | None = None,
) -> bool:
    """True when drawing still represents an in-flight or live exchange hedge binding."""
    st = str(meta.get("execution_status") or "").upper()
    ex_st = str(meta.get("exchange_status") or "").upper()
    if flat_gate and flat_gate.get("ok") and not flat_gate.get("real_session_active"):
        if int(flat_gate.get("open_orders_count") or 0) == 0:
            if st in ("FILLED", "CANCELLED", "ARCHIVED", "DRAFT", ""):
                return False
            if st in _UNRESOLVED_EXCHANGE_HLINE_STATUSES or ex_st in _UNRESOLVED_EXCHANGE_HLINE_STATUSES:
                return False
    if st in _UNRESOLVED_EXCHANGE_HLINE_STATUSES:
        return True
    for key in _EXCHANGE_ORDER_ID_META_KEYS:
        oid = str(meta.get(key) or "").strip()
        if oid and st not in ("", "DRAFT", "CANCELLED", "FILLED", "ARCHIVED"):
            return True
    return False


def safe_reset_purge_skip_reason(
    meta: dict[str, Any],
    *,
    hedge_setup_id: str,
    symbol: str,
    live_setup_id: str,
    flat_gate: dict[str, Any] | None,
) -> str | None:
    """Human-readable skip reason when safe-reset purge is not allowed for this hline."""
    del hedge_setup_id, symbol, live_setup_id
    if not is_hedge_hline_metadata(meta):
        return "not_hedge_hline_metadata"
    action = str(meta.get("hedge_action") or "").strip()
    if action and action not in _SAFE_RESET_SETUP_ACTIONS:
        return f"unsupported_action:{action or 'empty'}"
    if has_unresolved_exchange_hedge_binding(meta, flat_gate=flat_gate):
        st = str(meta.get("execution_status") or "").upper()
        if _drawing_has_exchange_order_identity(meta):
            return "unresolved_exchange_binding_with_order_id"
        return f"unresolved_exchange_binding_status:{st or 'unknown'}"
    return None


def should_purge_safe_reset_setup_hline(
    meta: dict[str, Any],
    *,
    hedge_setup_id: str,
    symbol: str,
    live_setup_id: str,
    flat_gate: dict[str, Any] | None = None,
) -> bool:
    """Explicit RESET SETUP: archive symbol-scoped HLM hedge hlines (SIM + LIVE preview), not exchange-bound."""
    return (
        safe_reset_purge_skip_reason(
            meta,
            hedge_setup_id=hedge_setup_id,
            symbol=symbol,
            live_setup_id=live_setup_id,
            flat_gate=flat_gate,
        )
        is None
    )


def purge_safe_reset_setup_hlines_for_reset(
    session: Any,
    *,
    symbol: str,
    hedge_setup_id: str,
    live_setup_id: str,
    flat_gate: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Remove persisted setup-owned HLM hedge hlines for explicit flat-gated RESET SETUP."""
    sym = str(symbol or "").upper()
    removed_ids: list[str] = []
    purge_decisions: list[dict[str, Any]] = []
    for drawing in list(session.drawings.get_drawings(sym, include_hidden=True)):
        if drawing.drawing_type != "hline":
            continue
        meta = dict(drawing.metadata or {})
        if not is_hedge_hline_metadata(meta):
            continue
        skip = safe_reset_purge_skip_reason(
            meta,
            hedge_setup_id=hedge_setup_id,
            symbol=sym,
            live_setup_id=live_setup_id,
            flat_gate=flat_gate,
        )
        decision = {
            "drawing_id": drawing.drawing_id,
            "hedge_action": str(meta.get("hedge_action") or ""),
            "execution_status": str(meta.get("execution_status") or ""),
            "exchange_status": str(meta.get("exchange_status") or ""),
            "purged": skip is None,
            "skip_reason": skip,
        }
        purge_decisions.append(decision)
        if skip is not None:
            continue
        did = drawing.drawing_id
        if session._selected_drawing_id == did:
            session._selected_drawing_id = None
        session.drawings.remove_drawing(did)
        removed_ids.append(did)
    if removed_ids:
        session.persist_drawings()
    return {
        "removed_count": len(removed_ids),
        "removed_drawing_ids": removed_ids,
        "purge_decisions": purge_decisions,
    }


def purge_sim_hedge_hlines_for_reset(session: Any, *, symbol: str, hedge_setup_id: str) -> dict[str, Any]:
    """Remove persisted SIM hedge action hlines for this setup (metadata-based, no new IDs)."""
    sym = str(symbol or "").upper()
    removed_ids: list[str] = []
    for drawing in list(session.drawings.get_drawings(sym, include_hidden=True)):
        if drawing.drawing_type != "hline":
            continue
        meta = dict(drawing.metadata or {})
        if not should_purge_sim_hedge_hline(meta, hedge_setup_id=hedge_setup_id, symbol=sym):
            continue
        did = drawing.drawing_id
        if session._selected_drawing_id == did:
            session._selected_drawing_id = None
        session.drawings.remove_drawing(did)
        removed_ids.append(did)
    if removed_ids:
        session.persist_drawings()
    return {"removed_count": len(removed_ids), "removed_drawing_ids": removed_ids}


def _hedge_line_visible_for_active_setup(meta: dict[str, Any], *, active_setup_id: str | None) -> bool:
    from .hlm_setup_lane_v1 import hedge_line_visible_for_active_setup

    return hedge_line_visible_for_active_setup(meta, active_setup_id=active_setup_id)


def _canonical_exchange_trigger_for_status_line(
    *,
    drawing_id: str,
    meta: dict[str, Any],
    sess_doc: dict[str, Any] | None,
) -> str | None:
    """Confirmed REAL exchange trigger for status (F15-B): order_map SSOT, then drawing metadata."""
    did = str(drawing_id or "")
    if sess_doc:
        omap = dict(sess_doc.get("order_map") or {})
        for mapped in omap.values():
            if not isinstance(mapped, dict):
                continue
            if str(mapped.get("drawing_id") or "") != did:
                continue
            oid = str(mapped.get("order_id") or "").strip()
            confirmed = mapped.get("confirmed_trigger_price")
            if oid and confirmed not in (None, ""):
                return str(confirmed)
    meta_trig = meta.get("hlm_exchange_trigger_price")
    if meta_trig not in (None, ""):
        return str(meta_trig)
    return None


def list_hedge_lines(session: Any, *, symbol: str) -> list[dict[str, Any]]:
    sym = str(symbol or "").strip().upper()
    from .hlm_setup_lane_v1 import active_setup_id_for_sim_lane

    active_setup_id = active_setup_id_for_sim_lane(sym)
    sess_doc: dict[str, Any] | None = None
    preview_doc: dict[str, Any] | None = None
    try:
        from .hlm_live_preview_sync_v1 import _load_real_session_doc_for_preview
        from .hlm_live_store_v1 import live_setup_id_from_hedge, load_preview, resolve_live_preview_dir

        sid = live_setup_id_from_hedge(active_setup_id) if active_setup_id else None
        preview_doc = load_preview(sym, sid, root=resolve_live_preview_dir()) if sid else None
        sess_doc = _load_real_session_doc_for_preview(preview_doc, symbol=sym)
    except Exception:
        sess_doc = None
        preview_doc = None
    rows: list[dict[str, Any]] = []
    for drawing in session.drawings.get_drawings(sym, include_hidden=True):
        if drawing.drawing_type != "hline":
            continue
        meta = dict(drawing.metadata or {})
        if not is_hedge_hline_metadata(meta):
            continue
        if not _hedge_line_visible_for_active_setup(meta, active_setup_id=active_setup_id):
            continue
        try:
            from .hlm_hedge_overlay_exclusivity_v1 import sim_hline_suppressed_for_canonical_real

            if sim_hline_suppressed_for_canonical_real(sess_doc, preview_doc, str(drawing.drawing_id or ""), meta):
                continue
        except Exception:
            pass
        exch_trig = _canonical_exchange_trigger_for_status_line(
            drawing_id=str(drawing.drawing_id or ""),
            meta=meta,
            sess_doc=sess_doc,
        )
        rows.append(
            {
                "drawing_id": drawing.drawing_id,
                "symbol": drawing.symbol,
                "price": drawing.price,
                "hedge_action": meta["hedge_action"],
                "action_label": ACTION_DISPLAY[meta["hedge_action"]]["label"],
                "trigger_direction": meta["trigger_direction"],
                "trigger_direction_label": direction_label(meta["trigger_direction"]),
                "execution_status": meta.get("exchange_status") or meta["execution_status"],
                "armed": meta["armed"],
                "exchange_order_id": meta.get("hlm_exchange_order_id"),
                "exchange_trigger_price": exch_trig,
                "hedge_setup_id": meta.get("hedge_setup_id"),
                "overlay_id": f"{drawing.drawing_id}:line",
            }
        )
    rows.sort(key=lambda r: (r.get("price") or 0), reverse=True)
    return rows


def append_real_order_map_status_lines(
    session: Any,
    *,
    symbol: str,
    session_doc: dict[str, Any],
    lines: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """F15-B: show authoritative REAL rows when chart hlines are suppressed for canonical overlays."""
    from .hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF

    sym = str(symbol or "").strip().upper()
    out = list(lines)
    index_by_did: dict[str, int] = {}
    for i, r in enumerate(out):
        did0 = str(r.get("drawing_id") or "")
        if did0:
            index_by_did[did0] = i
    for ref, row in (session_doc.get("order_map") or {}).items():
        if ref == LIVE_ENTRY_REF or not isinstance(row, dict):
            continue
        action = str(row.get("hedge_action") or "")
        did = str(row.get("drawing_id") or "")
        oid = str(row.get("order_id") or "").strip()
        if not action or not did or not oid:
            continue
        drawing = session.drawings.get_drawing(did)
        if drawing is None:
            continue
        meta = dict(drawing.metadata or {})
        exch_trig = _canonical_exchange_trigger_for_status_line(
            drawing_id=did,
            meta=meta,
            sess_doc=session_doc,
        )
        trig_from_map = row.get("confirmed_trigger_price") or row.get("trigger_price_exchange")
        if trig_from_map is not None and str(trig_from_map).strip():
            exch_trig = str(trig_from_map).strip()
        exec_st = str(
            row.get("execution_status")
            or meta.get("exchange_status")
            or meta.get("execution_status")
            or "ACTIVE"
        ).upper()
        if exec_st == "DRAFT":
            exec_st = "ACTIVE"
        real_row = {
            "drawing_id": did,
            "symbol": sym,
            "price": drawing.price,
            "hedge_action": action,
            "action_label": ACTION_DISPLAY[action]["label"],
            "trigger_direction": meta.get("trigger_direction"),
            "trigger_direction_label": direction_label(meta.get("trigger_direction")),
            "execution_status": exec_st,
            "armed": meta.get("armed"),
            "exchange_order_id": oid,
            "exchange_trigger_price": exch_trig,
            "hedge_setup_id": meta.get("hedge_setup_id"),
            "overlay_id": f"{did}:line",
            "live_line_ref": ref,
        }
        if did in index_by_did:
            prev = out[index_by_did[did]]
            prev_st = str(prev.get("execution_status") or "DRAFT").upper()
            prev_oid = str(prev.get("exchange_order_id") or "").strip()
            if prev_st == "DRAFT" or not prev_oid:
                out[index_by_did[did]] = {**prev, **real_row}
            continue
        out.append(real_row)
        index_by_did[did] = len(out) - 1
    out.sort(key=lambda r: (r.get("price") or 0), reverse=True)
    return out


def hlm_status(session: Any, *, symbol: str) -> dict[str, Any]:
    from . import hlm_dev_runtime_v1 as hlm_dev
    sym = str(symbol or "").strip().upper()
    setup_id = setup_id_for_symbol(sym)
    if sym and not setup_id and hlm_dev.sim_mode_enabled():
        setup_id = get_or_create_setup_id(sym)
    lines = list_hedge_lines(session, symbol=sym) if sym else []
    base = {
        "preview": True,
        "order_execution_disabled": True,
        "symbol": sym,
        "hedge_setup_id": setup_id,
        "mode": "DRAFT",
        "lines": lines,
        "position": {
            "long_size": None,
            "long_entry_avg": None,
            "max_hedge_pct": 50,
            "current_hedge_pct": None,
            "short_size": None,
            "short_entry_avg": None,
            "net_exposure": None,
            "mark_price": None,
            "original_main_qty": None,
        },
        "pnl": {
            "long_pnl": None,
            "short_pnl": None,
            "realized_hedge_pnl": None,
            "fees_funding": None,
            "total_net_pnl": None,
            "break_even": None,
        },
        "position_snapshot": None,
        "data_source": None,
        "bias": None,
        "snapshot_status": None,
        "simulation": False,
    }
    from .hlm_live_real_store_v1 import load_real_session
    from .hlm_live_store_v1 import live_setup_id_from_hedge

    if setup_id:
        sid = live_setup_id_from_hedge(setup_id)
        real_sess = load_real_session(sym, sid) if sym and sid else None
        if real_sess:
            from .hlm_live_pending_entry_v1 import pending_entry_session_active

            base["real_session_active"] = bool(real_sess.get("real_session_active"))
            base["pending_entry_session_active"] = pending_entry_session_active(real_sess)
        if real_sess and real_sess.get("real_session_active"):
            from .hlm_live_real_status_v1 import enrich_hlm_status_from_real_session
            from .hlm_live_pending_entry_v1 import apply_real_pending_entry_to_status

            lines = append_real_order_map_status_lines(
                session, symbol=sym, session_doc=real_sess, lines=lines
            )
            out = enrich_hlm_status_from_real_session(base, sym, real_sess, lines=lines)
            from .hlm_live_setup_reset_state_v1 import attach_live_setup_reset_authority

            attach_live_setup_reset_authority(out, symbol=sym, hedge_setup_id=setup_id)
            return apply_real_pending_entry_to_status(out, sym)
    if hlm_dev.sim_mode_enabled():
        from .hlm_manual_sim_lab_v1 import (
            build_lab_status,
            load_bundle,
            manual_lab_engaged,
            manual_sim_reset_pending,
            projected_be_with_initial_hedge,
        )
        from .hlm_manual_sim_status_v1 import (
            blocks_dev_scenario,
            empty_pre_fill_status,
            find_initial_hedge_line_price,
            idle_manual_sim_draft,
            should_use_empty_pre_fill,
            status_from_manual_lab_fills,
        )
        from .hlm_position_simulation_v1 import apply_snapshot_to_hlm_status, resolve_simulation_snapshot
        from .hlm_simulation_accounting_v1 import enrich_status_with_combined_be

        bundle = load_bundle(symbol=sym, hedge_setup_id=setup_id)
        if bundle is not None and blocks_dev_scenario(bundle):
            if should_use_empty_pre_fill(bundle):
                from .hlm_instrument_precision_v1 import instrument_for_status

                out = empty_pre_fill_status(base, bundle)
                out["instrument"] = instrument_for_status(sym)
                pe = bundle.pending_entry or {}
                hedge_px = find_initial_hedge_line_price(lines)
                if pe and hedge_px is not None:
                    try:
                        proj = projected_be_with_initial_hedge(
                            symbol=sym,
                            setup_id=bundle.sim_setup_id,
                            long_qty=Decimal(str(pe["qty"])),
                            long_price=Decimal(str(pe["assumed_fill_price"])),
                            hedge_open_price=hedge_px,
                        )
                    except Exception:
                        proj = {"ok": False}
                    if proj.get("ok"):
                        out["combined_be"] = {
                            "price": proj["price"],
                            "calculation_status": "projected",
                            "calculation_revision": None,
                            "kind": "PROJECTED",
                        }
                        pnl = dict(out.get("pnl") or {})
                        pnl["break_even"] = proj["price"]
                        out["pnl"] = pnl
            else:
                out = status_from_manual_lab_fills(base, bundle, lines)
        elif (bundle is not None and not manual_lab_engaged(bundle)) or (
            bundle is None and manual_sim_reset_pending(symbol=sym, hedge_setup_id=setup_id)
        ):
            from .hlm_instrument_precision_v1 import instrument_for_status

            out = idle_manual_sim_draft(base, symbol=sym, hedge_setup_id=setup_id)
            out["instrument"] = instrument_for_status(sym)
            out["lines"] = lines
            out["manual_sim_lab"] = build_lab_status(None)
            out["simulation_lab"] = False
        else:
            snap = resolve_simulation_snapshot(symbol=sym, hedge_setup_id=setup_id)
            merged = apply_snapshot_to_hlm_status(base, snap)
            merged = enrich_status_with_combined_be(merged, snap)
            from .hlm_exit_service_v1 import sync_exit_levels
            from .hlm_instrument_precision_v1 import instrument_for_status

            out = sync_exit_levels(merged)
            out["instrument"] = instrument_for_status(sym)
        if bundle is not None and out.get("manual_sim_lab") is None:
            out["manual_sim_lab"] = build_lab_status(bundle)
            out["simulation_lab"] = bool(out["manual_sim_lab"].get("simulation_lab_active"))
        elif out.get("manual_sim_lab") is None:
            out["manual_sim_lab"] = build_lab_status(None)
            out["simulation_lab"] = False
        out["not_live_filled"] = True
        from .hlm_live_pending_entry_v1 import apply_real_pending_entry_to_status
        from .hlm_live_setup_reset_state_v1 import attach_live_setup_reset_authority

        attach_live_setup_reset_authority(out, symbol=sym, hedge_setup_id=setup_id)
        return apply_real_pending_entry_to_status(out, sym)
    from .hlm_live_pending_entry_v1 import apply_real_pending_entry_to_status
    from .hlm_live_setup_reset_state_v1 import attach_live_setup_reset_authority

    attach_live_setup_reset_authority(base, symbol=sym, hedge_setup_id=setup_id)
    return apply_real_pending_entry_to_status(base, sym)