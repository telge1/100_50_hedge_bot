"""HLM combined BE exit lines — simulation only."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from . import hlm_dev_runtime_v1 as hlm_dev
from .hlm_exit_overlays_v1 import build_exit_overlay_payloads, overlay_id
from .hlm_exit_state_v1 import HlmExitLevelState, distance_pct, load_exit_state, save_exit_state
from .hlm_hedge_schema_v1 import HlmHedgeValidationError
from .hlm_instrument_precision_v1 import format_be_display_price, format_trade_price, round_trade_price
from .hlm_exit_orders_v1 import (
    enrich_status_with_exit_orders,
    exit_orders_enabled,
    tradeable_shared_be_price,
)


def _short_open(status: dict[str, Any]) -> bool:
    acct = status.get("accounting") or {}
    if acct.get("short_qty") is not None:
        try:
            return Decimal(str(acct["short_qty"])) > 0
        except Exception:
            pass
    snap = status.get("position_snapshot") or {}
    short = snap.get("short_position")
    if not short:
        pos = status.get("position") or {}
        sz = pos.get("short_size")
        try:
            return sz is not None and Decimal(str(sz)) > 0
        except Exception:
            return False
    try:
        return Decimal(str(short.get("size") or "0")) > 0
    except Exception:
        return False


def _be_unavailable(status: dict[str, Any]) -> bool:
    snap_st = str(status.get("snapshot_status") or "")
    if snap_st in ("missing", "inactive"):
        return True
    be = status.get("combined_be") or {}
    return str(be.get("calculation_status") or "") != "ok" or not be.get("price")


def sync_exit_levels(status: dict[str, Any]) -> dict[str, Any]:
    """Merge exit level state into hlm status; auto-reset on new calculation_revision."""
    if not hlm_dev.sim_mode_enabled():
        return status
    sym = str(status.get("symbol") or "").upper()
    setup = str(status.get("hedge_setup_id") or "").strip()
    out = dict(status)
    if sym and setup:
        from .hlm_manual_sim_lab_v1 import load_bundle, manual_lab_engaged, manual_sim_reset_pending

        bundle = load_bundle(symbol=sym, hedge_setup_id=setup)
        if manual_sim_reset_pending(symbol=sym, hedge_setup_id=setup) and not manual_lab_engaged(bundle):
            out["exit_levels"] = {
                "exit_status": "unavailable",
                "long_tp_price": None,
                "short_sl_price": None,
                "long_tp_distance_pct": None,
                "short_sl_distance_pct": None,
            }
            return out
    if not sym or not setup or _be_unavailable(out):
        out["exit_levels"] = {
            "exit_status": "unavailable",
            "long_tp_price": None,
            "short_sl_price": None,
            "long_tp_distance_pct": None,
            "short_sl_distance_pct": None,
        }
        return out
    be_block = out.get("combined_be") or {}
    be_price = Decimal(str(be_block["price"]))
    rev = str(be_block.get("calculation_revision") or "")
    state = load_exit_state(setup, symbol=sym)
    short_open = _short_open(out)
    from .hlm_exit_orders_v1 import bootstrap_be_exit_prices
    from .hlm_exit_phase_v1 import initial_phase_active

    ltp, slp = bootstrap_be_exit_prices(out)
    be_trade = tradeable_shared_be_price(sym, be_price, out) if exit_orders_enabled() else be_price
    if be_trade is None:
        be_trade = be_price
    init_tp = state.initial_long_tp_price if state else None
    if init_tp is None and state is None:
        init_tp = None
    if state and initial_phase_active(state):
        tp_init = state.long_tp_price or init_tp or be_trade
        sl_init = state.short_sl_price if short_open else None
    else:
        tp_init = ltp if ltp is not None else be_trade
        sl_init = slp if short_open and slp is not None else (be_trade if short_open else None)
    if state is None or state.symbol != sym or state.hedge_setup_id != setup:
        state = HlmExitLevelState(
            hedge_setup_id=setup,
            symbol=sym,
            long_tp_price=tp_init,
            short_sl_price=sl_init,
            applied_revision=rev,
        )
        save_exit_state(state)
    elif state.applied_revision != rev and not initial_phase_active(state):
        state = HlmExitLevelState(
            hedge_setup_id=setup,
            symbol=sym,
            long_tp_price=tp_init,
            short_sl_price=sl_init,
            applied_revision=rev,
            selected_exit=state.selected_exit,
            initial_long_tp_price=state.initial_long_tp_price,
            dynamic_exits_armed=state.dynamic_exits_armed,
            setup_completed=state.setup_completed,
            deferred_disabled=state.deferred_disabled,
        )
        save_exit_state(state)
    elif not short_open:
        if state.short_sl_price is not None:
            state = HlmExitLevelState(
                hedge_setup_id=setup,
                symbol=sym,
                long_tp_price=state.long_tp_price or be_price,
                short_sl_price=None,
                applied_revision=state.applied_revision,
                selected_exit=state.selected_exit,
            )
            save_exit_state(state)
    else:
        if state.long_tp_price is None:
            state.long_tp_price = be_price
        if state.short_sl_price is None and short_open:
            state.short_sl_price = be_price
            save_exit_state(state)
    def _fmt_exit(px: Decimal | None) -> str | None:
        if px is None:
            return None
        try:
            return format_trade_price(sym, px)
        except ValueError:
            return format(px, "f")

    out["exit_levels"] = {
        "exit_status": "SIMULATION",
        "exit_phase": "initial" if initial_phase_active(state) else "dynamic",
        "hedge_setup_id": setup,
        "symbol": sym,
        "initial_long_tp_price": _fmt_exit(state.initial_long_tp_price),
        "long_tp_price": _fmt_exit(state.long_tp_price),
        "short_sl_price": _fmt_exit(state.short_sl_price),
        "long_tp_distance_pct": (
            format(distance_pct(state.long_tp_price, be_price), "f")
            if distance_pct(state.long_tp_price, be_price) is not None
            else None
        ),
        "short_sl_distance_pct": (
            format(distance_pct(state.short_sl_price, be_price), "f")
            if distance_pct(state.short_sl_price, be_price) is not None
            else None
        ),
        "applied_revision": state.applied_revision,
        "selected_exit": state.selected_exit,
    }
    if exit_orders_enabled():
        return enrich_status_with_exit_orders(out)
    from .hlm_expected_exit_pnl_v1 import enrich_status_with_expected_exit_pnl

    return enrich_status_with_expected_exit_pnl(out)


def build_exit_overlays_for_symbol(symbol: str, status: dict[str, Any]) -> list[dict[str, Any]]:
    sym = symbol.upper()
    if str(status.get("symbol") or "").upper() != sym:
        return []
    if _be_unavailable(status):
        return []
    setup = str(status.get("hedge_setup_id") or "")
    exits = status.get("exit_levels") or {}
    if exits.get("exit_status") != "SIMULATION":
        return []
    be = status.get("combined_be") or {}
    be_price = str(be.get("price"))
    long_tp = exits.get("long_tp_price")
    short_sl = exits.get("short_sl_price")
    short_open = _short_open(status)
    be_disp = format_be_display_price(sym, be_price) or be_price
    rows = build_exit_overlay_payloads(
        hedge_setup_id=setup,
        symbol=sym,
        combined_be_price=str(be_disp),
        long_tp_price=str(long_tp) if long_tp else None,
        short_sl_price=str(short_sl) if short_sl else None,
        short_open=short_open,
        selected=str(exits.get("selected_exit") or "") or None,
    )
    from .hlm_sim_overlays_v1 import append_simulation_overlays

    return append_simulation_overlays(rows, status=status)


def append_hlm_exit_overlays(overlays: list[dict[str, Any]], symbol: str, workspace: Any) -> list[dict[str, Any]]:
    if not hlm_dev.sim_mode_enabled():
        return overlays
    from .hlm_hedge_service_v1 import hlm_status
    from .hlm_manual_sim_status_v1 import manual_lab_ssot
    from .hlm_manual_sim_lab_v1 import load_bundle
    from .hlm_setup_registry_v1 import setup_id_for_symbol
    from .hlm_sim_overlays_v1 import build_manual_lab_chart_overlays, strip_hlm_system_overlays

    sym = str(symbol or "").upper()
    setup = setup_id_for_symbol(sym)
    bundle = load_bundle(symbol=sym, hedge_setup_id=setup) if setup else None
    base = strip_hlm_system_overlays(overlays)
    from .hlm_live_entry_overlay_v1 import append_live_preview_prepared_limit_overlay

    base = append_live_preview_prepared_limit_overlay(base, symbol=sym, workspace=workspace)
    st = hlm_status(workspace, symbol=sym)
    mode = str(st.get("mode") or "")
    from .hlm_live_hedge_overlay_v1 import append_real_hedge_open_overlay
    from .hlm_live_entry_overlay_v1 import append_real_limit_entry_overlay
    from .hlm_live_pending_entry_v1 import hlm_symbol_session_owned
    from .hlm_live_real_store_v1 import load_real_session
    from .hlm_live_store_v1 import live_setup_id_from_hedge

    sess_real = None
    if setup:
        sid = live_setup_id_from_hedge(setup)
        sess_real = load_real_session(sym, sid) or {}
    if sess_real and sess_real.get("real_session_active"):
        merged = append_real_limit_entry_overlay(base, symbol=sym, workspace=workspace)
        merged = append_real_hedge_open_overlay(merged, symbol=sym)
        from .hlm_live_partial_tp_overlay_v1 import append_real_partial_tp_overlay

        merged = append_real_partial_tp_overlay(merged, symbol=sym)
        from .hlm_live_close_rest_overlay_v1 import append_real_close_rest_overlay

        merged = append_real_close_rest_overlay(merged, symbol=sym)
        from .hlm_live_rehedge_overlay_v1 import append_real_rehedge_overlay

        merged = append_real_rehedge_overlay(merged, symbol=sym)
        from .hlm_live_real_be_exit_overlay_v1 import append_real_be_exit_overlays

        merged = append_real_be_exit_overlays(
            merged,
            symbol=sym,
            setup_id=sid,
            session=sess_real,
        )
        return merged
    if manual_lab_ssot(bundle) or mode in ("MANUAL_LAB_PREPARED", "MANUAL_LAB"):
        lab_overlays = build_manual_lab_chart_overlays(st)
        if setup and sess_real and hlm_symbol_session_owned(sess_real):
            lab_overlays = [
                o
                for o in lab_overlays
                if str((o.get("metadata") or {}).get("hlm_exit_kind") or "") != "long_limit_prepared"
            ]
        return base + lab_overlays
    if mode == "DRAFT" and not st.get("simulation"):
        return base
    st = sync_exit_levels(st)
    extra = build_exit_overlays_for_symbol(sym, st)
    if extra:
        return base + extra
    return base


def _timed_workspace_snapshot(workspace: Any) -> dict[str, Any]:
    import time

    from .hlm_http_request_timing_v1 import current_http_timing

    t0 = time.monotonic()
    snap = workspace.snapshot()
    ms = (time.monotonic() - t0) * 1000.0
    ht = current_http_timing()
    if ht is not None:
        ht.marks["workspace_snapshot_ms"] = round(ms, 2)
        ht.mark("workspace_snapshot_done")
    return snap


def _parse_exit_overlay_id(overlay_id: str) -> tuple[str, str] | None:
    oid = str(overlay_id or "")
    prefix = "hlm-exit:"
    if not oid.startswith(prefix):
        return None
    rest = oid[len(prefix) :]
    if ":" not in rest:
        return None
    setup, kind = rest.rsplit(":", 1)
    if kind == "hedge_close_25_real" and ":" in setup:
        setup, _ = setup.rsplit(":", 1)
    if kind not in (
        "combined_be",
        "long_tp",
        "short_sl",
        "short_tp",
        "long_sl",
        "long_limit_real",
        "long_limit_prepared",
        "long_limit_prepared_real",
        "hedge_open_real",
        "hedge_close_25_real",
        "hedge_close_rest_real",
        "re_hedge_real",
    ):
        return None
    return setup, kind


def handle_exit_chart_event(workspace: Any, body: dict[str, Any]) -> dict[str, Any]:
    from .hlm_hedge_service_v1 import hlm_status

    kind = str(body.get("type") or "")
    oid = str(body.get("overlay_id") or "")
    parsed = _parse_exit_overlay_id(oid)
    if not parsed:
        return workspace.snapshot()
    setup_id, exit_kind = parsed
    sym = str(body.get("symbol") or workspace.symbol or "").upper()
    st = sync_exit_levels(hlm_status(workspace, symbol=sym))
    if st.get("hedge_setup_id") != setup_id:
        return {"success": False, "error": "setup_mismatch", **workspace.snapshot()}
    if kind == "hit":
        state = load_exit_state(setup_id, symbol=sym)
        if state:
            state = HlmExitLevelState(
                hedge_setup_id=setup_id,
                symbol=sym,
                long_tp_price=state.long_tp_price,
                short_sl_price=state.short_sl_price,
                applied_revision=state.applied_revision,
                selected_exit=exit_kind,
            )
            save_exit_state(state)
        st = sync_exit_levels(hlm_status(workspace, symbol=sym))
        return {"success": True, "hlm": st, **workspace.snapshot()}
    if kind == "drag" and exit_kind == "long_limit_prepared_real":
        price = body.get("price")
        if price is None:
            return {
                "success": False,
                "error": "entry_drag_missing_price",
                "hlm": st,
                **workspace.snapshot(),
            }
        try:
            from .hlm_prepared_entry_drag_v1 import real_operator_prepared_entry_drag

            drag_out = real_operator_prepared_entry_drag(
                workspace, {**body, "hedge_setup_id": setup_id, "price": price}
            )
        except HlmHedgeValidationError as exc:
            return {
                "success": False,
                "error": str(exc),
                "hlm": st,
                **workspace.snapshot(),
            }
        return {**drag_out, **workspace.snapshot()}
    if kind == "drag" and exit_kind == "long_limit_prepared":
        price = body.get("price")
        if price is None:
            return {
                "success": False,
                "error": "entry_drag_missing_price",
                "hlm": st,
                **workspace.snapshot(),
            }
        from .hlm_manual_sim_lab_v1 import load_bundle

        bundle_before = load_bundle(symbol=sym, hedge_setup_id=setup_id)
        old_prepared_px = None
        if bundle_before and bundle_before.pending_entry:
            old_prepared_px = bundle_before.pending_entry.get("limit_price")
        try:
            from .hlm_prepared_entry_drag_v1 import prepared_entry_limit_drag

            drag_out = prepared_entry_limit_drag(workspace, {**body, "hedge_setup_id": setup_id, "price": price})
        except HlmHedgeValidationError as exc:
            return {
                "success": False,
                "error": str(exc),
                "hlm": st,
                **workspace.snapshot(),
            }
        from .hlm_entry_drag_audit_v1 import audit_drag_release
        from .hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
        from .hlm_live_store_v1 import live_setup_id_from_hedge
        ped = (drag_out.get("prepared_entry_drag") or {}) if drag_out.get("success") else {}
        audit_drag_release(
            symbol=sym,
            hedge_setup_id=setup_id,
            live_setup_id=live_setup_id_from_hedge(setup_id),
            overlay_id=oid,
            overlay_role="long_limit_prepared",
            handler="prepared_entry_limit_drag",
            old_confirmed_price=old_prepared_px,
            requested_price=price,
            prepared_out=drag_out,
            preflight={"confirm_required": drag_out.get("confirm_required"), "reason": drag_out.get("reason")},
            success=bool(drag_out.get("success")),
            actual_exchange_writes=int(drag_out.get("actual_exchange_writes") or drag_out.get("exchange_writes") or 0),
            confirmed_exchange_price=ped.get("limit_price") if ped else old_prepared_px,
            error=str(drag_out.get("error") or "") or None,
        )
        snap = workspace.snapshot()
        if drag_out.get("chart_rollback"):
            snap["chart_rollback"] = True
            snap["revert_price"] = drag_out.get("revert_price")
        if drag_out.get("confirm_required"):
            snap["chart_rollback"] = True
            return {**snap, **drag_out}
        return {**snap, **drag_out}

    if kind == "drag" and exit_kind == "long_limit_real":
        price = body.get("price")
        if price is None:
            return {
                "success": False,
                "error": "entry_drag_missing_price",
                **workspace.snapshot(),
            }
        real_entry: dict | None = None
        sid = None
        old_confirmed = None
        preflight: dict | None = None
        try:
            from .hlm_entry_drag_audit_v1 import audit_drag_release
            from .hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
            from .hlm_live_store_v1 import live_setup_id_from_hedge
            from .hlm_live_pending_entry_v1 import pending_entry_session_active
            from .hlm_live_real_session_v1 import real_session_active
            from .hlm_live_real_store_v1 import load_real_session
            from .hlm_live_service_v1 import live_real_entry_amend

            sid = live_setup_id_from_hedge(setup_id)
            sess_doc = load_real_session(sym, sid) or {}
            om_row = (sess_doc.get("order_map") or {}).get(LIVE_ENTRY_REF) or {}
            old_confirmed = om_row.get("confirmed_limit_price") or sess_doc.get("entry_limit_price_exchange")
            if real_session_active(sym, sid) or pending_entry_session_active(sess_doc):
                real_entry = live_real_entry_amend(
                    {
                        "symbol": sym,
                        "live_setup_id": sid,
                        "limit_price": str(price),
                        "user_confirmed_immediate": body.get("user_confirmed_immediate") is True,
                        "overlay_id": oid,
                        "drag_id": oid,
                    }
                )
                preflight = (real_entry or {}).get("preflight") if isinstance(real_entry, dict) else None
                audit_drag_release(
                    symbol=sym,
                    hedge_setup_id=setup_id,
                    live_setup_id=sid,
                    overlay_id=oid,
                    overlay_role="long_limit_real",
                    handler="live_real_entry_amend",
                    old_confirmed_price=old_confirmed,
                    requested_price=price,
                    preflight=preflight or {},
                    real_entry=real_entry or {},
                    quote_snapshot=(preflight or {}).get("quote_snapshot") if preflight else None,
                    order_id=(real_entry or {}).get("order_id") or om_row.get("order_id"),
                    success=bool(real_entry and real_entry.get("ok")),
                    actual_exchange_writes=int((real_entry or {}).get("actual_exchange_writes") or 0),
                    confirmed_exchange_price=(real_entry or {}).get("price") if real_entry and real_entry.get("ok") else old_confirmed,
                    error=(
                        str((real_entry or {}).get("reason") or (real_entry or {}).get("error") or "")
                        or None
                    ),
                    timing=(real_entry or {}).get("timing") if isinstance(real_entry, dict) else None,
                )
                from .hlm_execution_timing_audit_v1 import append_execution_timing_audit

                append_execution_timing_audit(
                    symbol=sym,
                    live_setup_id=sid,
                    operation="real_entry_amend_drag",
                    extra={
                        "ok": bool(real_entry and real_entry.get("ok")),
                        "actual_exchange_writes": int((real_entry or {}).get("actual_exchange_writes") or 0),
                        "overlay_id": oid,
                    },
                )
        except Exception:
            real_entry = {"ok": False, "error": "real_entry_amend_hook_failed"}
        snap = _timed_workspace_snapshot(workspace)
        if real_entry is not None:
            snap = {**snap, "real_entry_amend": real_entry}
            from .hlm_http_request_timing_v1 import current_http_timing

            ht = current_http_timing()
            if ht is not None:
                snap["http_request_timing"] = ht.to_dict()
            if real_entry.get("timing"):
                snap["entry_amend_timing"] = real_entry.get("timing")
            if real_entry.get("revert_price") or not real_entry.get("ok"):
                snap["chart_rollback"] = bool(real_entry.get("chart_rollback", not real_entry.get("ok")))
                snap["revert_price"] = real_entry.get("revert_price") or old_confirmed
            if real_entry.get("confirm_required"):
                snap["chart_rollback"] = True
                snap["revert_price"] = real_entry.get("revert_price") or old_confirmed
        return {"success": bool(real_entry and real_entry.get("ok")), **snap}

    if kind == "drag" and exit_kind == "hedge_open_real":
        price = body.get("price")
        if price is None:
            return {
                "success": False,
                "error": "hedge_drag_missing_price",
                **workspace.snapshot(),
            }
        hedge_out: dict | None = None
        old_confirmed = None
        preflight: dict | None = None
        try:
            from .hlm_entry_drag_audit_v1 import audit_drag_release
            from .hlm_live_drawing_ref_v1 import resolve_preview_line
            from .hlm_live_hedge_stop_amend_v1 import confirmed_hedge_trigger_revert, hedge_stop_amend_preflight
            from .hlm_live_real_store_v1 import load_real_session
            from .hlm_live_service_v1 import live_real_hedge_stop_amend
            from .hlm_live_store_v1 import live_setup_id_from_hedge, load_preview, resolve_live_preview_dir

            sid = live_setup_id_from_hedge(setup_id)
            doc = load_real_session(sym, sid) or {}
            preview = load_preview(sym, sid, root=resolve_live_preview_dir()) or {}
            meta = body.get("metadata") or {}
            live_ref = str(meta.get("live_line_ref") or "")
            line = resolve_preview_line(preview, live_line_ref=live_ref or None, sim_drawing_id=None)
            if not live_ref:
                live_ref = str(line.get("live_line_ref") or "")
            old_confirmed = confirmed_hedge_trigger_revert(doc, line, live_ref)
            from decimal import Decimal

            preflight = hedge_stop_amend_preflight(
                symbol=sym,
                session=doc,
                line=line,
                live_line_ref=live_ref,
                new_trigger_raw=Decimal(str(price)),
            )
            if preflight.get("ok"):
                mapped = (doc.get("order_map") or {}).get(live_ref) or {}
                hedge_out = live_real_hedge_stop_amend(
                    {
                        "symbol": sym,
                        "live_setup_id": sid,
                        "trigger_price": str(price),
                        "price": str(price),
                        "live_line_ref": live_ref,
                        "sim_drawing_id": line.get("sim_drawing_id"),
                        "order_id": meta.get("order_id") or mapped.get("order_id"),
                        "overlay_id": oid,
                        "drag_id": oid,
                        "client_dispatch_mono_ms": body.get("client_dispatch_mono_ms"),
                    }
                )
            else:
                hedge_out = {"ok": False, **(preflight or {})}
            audit_drag_release(
                symbol=sym,
                hedge_setup_id=setup_id,
                live_setup_id=sid,
                overlay_id=oid,
                overlay_role="hedge_open_real",
                handler="live_real_hedge_stop_amend",
                old_confirmed_price=old_confirmed,
                requested_price=price,
                preflight=preflight or {},
                real_entry=hedge_out or {},
                success=bool(hedge_out and hedge_out.get("ok")),
                actual_exchange_writes=int((hedge_out or {}).get("actual_exchange_writes") or 0),
                confirmed_exchange_price=(hedge_out or {}).get("new_trigger") if hedge_out and hedge_out.get("ok") else old_confirmed,
                error=str((hedge_out or {}).get("reason") or (hedge_out or {}).get("error") or "") or None,
                timing=(hedge_out or {}).get("timing") if isinstance(hedge_out, dict) else None,
            )
            from .hlm_execution_timing_audit_v1 import append_execution_timing_audit

            append_execution_timing_audit(
                symbol=sym,
                live_setup_id=sid,
                operation="real_hedge_stop_amend_drag",
                extra={
                    "ok": bool(hedge_out and hedge_out.get("ok")),
                    "actual_exchange_writes": int((hedge_out or {}).get("actual_exchange_writes") or 0),
                    "overlay_id": oid,
                },
            )
        except Exception:
            hedge_out = {"ok": False, "error": "hedge_stop_amend_hook_failed"}
        snap = _timed_workspace_snapshot(workspace)
        if hedge_out is not None:
            snap = {**snap, "real_hedge_stop_amend": hedge_out}
            if hedge_out.get("revert_price") or not hedge_out.get("ok"):
                snap["chart_rollback"] = bool(hedge_out.get("chart_rollback", not hedge_out.get("ok")))
                snap["revert_price"] = hedge_out.get("revert_price") or old_confirmed
        return {"success": bool(hedge_out and hedge_out.get("ok")), **snap}

    if kind == "drag" and exit_kind == "hedge_close_25_real":
        price = body.get("price")
        if price is None:
            return {
                "success": False,
                "error": "partial_tp_drag_missing_price",
                **workspace.snapshot(),
            }
        tp_out: dict | None = None
        old_confirmed = None
        preflight: dict | None = None
        try:
            from decimal import Decimal

            from .hlm_entry_drag_audit_v1 import audit_drag_release
            from .hlm_live_drawing_ref_v1 import drag_request_sim_drawing_id, resolve_preview_line
            from .hlm_live_partial_tp_amend_preflight_v1 import (
                confirmed_partial_tp_trigger_revert,
                partial_tp_amend_preflight,
            )
            from .hlm_live_real_store_v1 import load_real_session
            from .hlm_live_service_v1 import live_real_partial_tp_amend
            from .hlm_live_store_v1 import live_setup_id_from_hedge, load_preview, resolve_live_preview_dir

            sid = live_setup_id_from_hedge(setup_id)
            doc = load_real_session(sym, sid) or {}
            preview = load_preview(sym, sid, root=resolve_live_preview_dir()) or {}
            meta = body.get("metadata") or {}
            prefix = f"hlm-exit:{setup_id}:"
            suffix = ":hedge_close_25_real"
            live_ref = ""
            if oid.startswith(prefix) and oid.endswith(suffix):
                live_ref = oid[len(prefix):-len(suffix)]
            if not live_ref:
                raise HlmHedgeValidationError("partial_tp_identity_missing")
            mapped = (doc.get("order_map") or {}).get(live_ref) or {}
            if not mapped.get("order_id"):
                raise HlmHedgeValidationError("partial_tp_order_unresolved")
            if meta.get("live_line_ref") and str(meta["live_line_ref"]) != live_ref:
                raise HlmHedgeValidationError("partial_tp_identity_mismatch")
            if meta.get("order_id") and str(meta["order_id"]) != str(mapped["order_id"]):
                raise HlmHedgeValidationError("partial_tp_order_mismatch")
            line = resolve_preview_line(
                preview,
                live_line_ref=live_ref,
                sim_drawing_id=None,
            )
            if str(line.get("live_line_ref") or "") != live_ref:
                raise HlmHedgeValidationError("partial_tp_identity_mismatch")
            if not line:
                tp_out = {"ok": False, "error": "partial_tp_preview_line_not_found"}
            if not live_ref and line:
                live_ref = str(line.get("live_line_ref") or "")
            if tp_out is not None:
                pass
            else:
                old_confirmed = confirmed_partial_tp_trigger_revert(doc, line, live_ref)
            if tp_out is None:
                preflight = partial_tp_amend_preflight(
                    symbol=sym,
                    session=doc,
                    line=line,
                    live_line_ref=live_ref,
                    new_trigger_raw=Decimal(str(price)),
                )
                if preflight.get("ok"):
                    mapped = (doc.get("order_map") or {}).get(live_ref) or {}
                    tp_out = live_real_partial_tp_amend(
                        {
                            "symbol": sym,
                            "live_setup_id": sid,
                            "trigger_price": str(price),
                            "price": str(price),
                            "live_line_ref": live_ref,
                            "sim_drawing_id": line.get("sim_drawing_id"),
                            "order_id": mapped.get("order_id"),
                            "overlay_id": oid,
                            "drag_id": oid,
                            "client_dispatch_mono_ms": body.get("client_dispatch_mono_ms"),
                        }
                    )
                else:
                    tp_out = {"ok": False, **(preflight or {})}
        except HlmHedgeValidationError as exc:
            tp_out = {"ok": False, "error": str(exc)}
        except Exception:
            tp_out = {"ok": False, "error": "partial_tp_amend_hook_failed"}
        if tp_out is not None:
            try:
                from .hlm_entry_drag_audit_v1 import audit_drag_release
                from .hlm_execution_timing_audit_v1 import append_execution_timing_audit
                from .hlm_live_store_v1 import live_setup_id_from_hedge

                sid = live_setup_id_from_hedge(setup_id)
                audit_drag_release(
                    symbol=sym,
                    hedge_setup_id=setup_id,
                    live_setup_id=sid,
                    overlay_id=oid,
                    overlay_role="hedge_close_25_real",
                    handler="live_real_partial_tp_amend",
                    old_confirmed_price=old_confirmed,
                    requested_price=price,
                    preflight=preflight or {},
                    real_entry=tp_out or {},
                    success=bool(tp_out and tp_out.get("ok")),
                    actual_exchange_writes=int((tp_out or {}).get("actual_exchange_writes") or 0),
                    confirmed_exchange_price=(tp_out or {}).get("new_trigger") if tp_out and tp_out.get("ok") else old_confirmed,
                    error=str((tp_out or {}).get("reason") or (tp_out or {}).get("error") or "") or None,
                    timing=(tp_out or {}).get("timing") if isinstance(tp_out, dict) else None,
                )
                append_execution_timing_audit(
                    symbol=sym,
                    live_setup_id=sid,
                    operation="real_partial_tp_amend_drag",
                    extra={
                        "ok": bool(tp_out and tp_out.get("ok")),
                        "actual_exchange_writes": int((tp_out or {}).get("actual_exchange_writes") or 0),
                        "overlay_id": oid,
                    },
                )
            except Exception:
                pass
        snap = _timed_workspace_snapshot(workspace)
        if tp_out is not None:
            snap = {**snap, "real_partial_tp_amend": tp_out}
            if tp_out.get("revert_price") or not tp_out.get("ok"):
                snap["chart_rollback"] = bool(tp_out.get("chart_rollback", not tp_out.get("ok")))
                snap["revert_price"] = tp_out.get("revert_price") or old_confirmed
        return {"success": bool(tp_out and tp_out.get("ok")), **snap}

    if kind == "drag" and exit_kind == "hedge_close_rest_real":
        price = body.get("price")
        if price is None:
            return {
                "success": False,
                "error": "close_rest_drag_missing_price",
                **workspace.snapshot(),
            }
        cr_out: dict | None = None
        old_confirmed = None
        preflight: dict | None = None
        try:
            from decimal import Decimal

            from .hlm_entry_drag_audit_v1 import audit_drag_release
            from .hlm_live_close_rest_amend_preflight_v1 import (
                close_rest_amend_preflight,
                confirmed_close_rest_trigger_revert,
                synthetic_close_rest_line,
            )
            from .hlm_live_close_rest_gate_v1 import CLOSE_REST_AUTO_LINE_REF
            from .hlm_live_real_store_v1 import load_real_session
            from .hlm_live_service_v1 import live_real_close_rest_amend
            from .hlm_live_store_v1 import live_setup_id_from_hedge

            sid = live_setup_id_from_hedge(setup_id)
            doc = load_real_session(sym, sid) or {}
            meta = body.get("metadata") or {}
            live_ref = str(meta.get("live_line_ref") or CLOSE_REST_AUTO_LINE_REF)
            line = synthetic_close_rest_line(doc, live_ref)
            old_confirmed = confirmed_close_rest_trigger_revert(doc, line, live_ref)
            preflight = close_rest_amend_preflight(
                symbol=sym,
                session=doc,
                line=line,
                live_line_ref=live_ref,
                new_trigger_raw=Decimal(str(price)),
            )
            if preflight.get("ok"):
                mapped = (doc.get("order_map") or {}).get(live_ref) or {}
                cr_out = live_real_close_rest_amend(
                    {
                        "symbol": sym,
                        "live_setup_id": sid,
                        "trigger_price": str(price),
                        "price": str(price),
                        "live_line_ref": live_ref,
                        "order_id": meta.get("order_id") or mapped.get("order_id"),
                        "overlay_id": oid,
                        "drag_id": oid,
                        "client_dispatch_mono_ms": body.get("client_dispatch_mono_ms"),
                    }
                )
            else:
                cr_out = {"ok": False, **(preflight or {})}
            audit_drag_release(
                symbol=sym,
                hedge_setup_id=setup_id,
                live_setup_id=sid,
                overlay_id=oid,
                overlay_role="hedge_close_rest_real",
                handler="live_real_close_rest_amend",
                old_confirmed_price=old_confirmed,
                requested_price=price,
                preflight=preflight or {},
                real_entry=cr_out or {},
                success=bool(cr_out and cr_out.get("ok")),
                actual_exchange_writes=int((cr_out or {}).get("actual_exchange_writes") or 0),
                confirmed_exchange_price=(cr_out or {}).get("new_trigger") if cr_out and cr_out.get("ok") else old_confirmed,
                error=str((cr_out or {}).get("reason") or (cr_out or {}).get("error") or "") or None,
                timing=(cr_out or {}).get("timing") if isinstance(cr_out, dict) else None,
            )
            from .hlm_execution_timing_audit_v1 import append_execution_timing_audit

            append_execution_timing_audit(
                symbol=sym,
                live_setup_id=sid,
                operation="real_close_rest_amend_drag",
                extra={
                    "ok": bool(cr_out and cr_out.get("ok")),
                    "actual_exchange_writes": int((cr_out or {}).get("actual_exchange_writes") or 0),
                    "overlay_id": oid,
                },
            )
        except Exception:
            cr_out = {"ok": False, "error": "close_rest_amend_hook_failed"}
        snap = _timed_workspace_snapshot(workspace)
        if cr_out is not None:
            snap = {**snap, "real_close_rest_amend": cr_out}
            if cr_out.get("revert_price") or not cr_out.get("ok"):
                snap["chart_rollback"] = bool(cr_out.get("chart_rollback", not cr_out.get("ok")))
                snap["revert_price"] = cr_out.get("revert_price") or old_confirmed
        return {"success": bool(cr_out and cr_out.get("ok")), **snap}

    if kind == "drag" and exit_kind == "re_hedge_real":
        price = body.get("price")
        if price is None:
            return {"success": False, "error": "rehedge_drag_missing_price", **workspace.snapshot()}
        rh_out: dict | None = None
        old_confirmed = None
        preflight: dict | None = None
        try:
            from decimal import Decimal

            from .hlm_entry_drag_audit_v1 import audit_drag_release
            from .hlm_live_real_store_v1 import load_real_session
            from .hlm_live_service_v1 import live_real_rehedge_amend
            from .hlm_live_rehedge_amend_preflight_v1 import confirmed_rehedge_trigger_revert, rehedge_amend_preflight
            from .hlm_live_store_v1 import live_setup_id_from_hedge

            sid = live_setup_id_from_hedge(setup_id)
            doc = load_real_session(sym, sid) or {}
            meta = body.get("metadata") or {}
            live_ref = str(meta.get("live_line_ref") or "")
            from .hlm_live_rehedge_validation_v1 import find_rehedge_preview_line
            from .hlm_live_store_v1 import load_preview, resolve_live_preview_dir

            preview_doc = load_preview(sym, sid, root=resolve_live_preview_dir())
            line = find_rehedge_preview_line(preview_doc) or {}
            if live_ref:
                line = dict(line)
                line["live_line_ref"] = live_ref
            old_confirmed = confirmed_rehedge_trigger_revert(doc, line, live_ref or str(line.get("live_line_ref") or ""))
            preflight = rehedge_amend_preflight(
                symbol=sym,
                session=doc,
                line=line,
                live_line_ref=live_ref or str(line.get("live_line_ref") or ""),
                new_trigger_raw=Decimal(str(price)),
            )
            if preflight.get("ok"):
                mapped = (doc.get("order_map") or {}).get(live_ref or str(line.get("live_line_ref") or "")) or {}
                rh_out = live_real_rehedge_amend(
                    {
                        "symbol": sym,
                        "live_setup_id": sid,
                        "trigger_price": str(price),
                        "price": str(price),
                        "live_line_ref": live_ref or line.get("live_line_ref"),
                        "order_id": meta.get("order_id") or mapped.get("order_id"),
                        "overlay_id": oid,
                        "drag_id": oid,
                        "client_dispatch_mono_ms": body.get("client_dispatch_mono_ms"),
                    }
                )
            else:
                rh_out = {"ok": False, **(preflight or {})}
            audit_drag_release(
                symbol=sym,
                hedge_setup_id=setup_id,
                live_setup_id=sid,
                overlay_id=oid,
                overlay_role="re_hedge_real",
                handler="live_real_rehedge_amend",
                old_confirmed_price=old_confirmed,
                requested_price=price,
                preflight=preflight or {},
                real_entry=rh_out or {},
                success=bool(rh_out and rh_out.get("ok")),
                actual_exchange_writes=int((rh_out or {}).get("actual_exchange_writes") or 0),
                confirmed_exchange_price=(rh_out or {}).get("new_trigger") if rh_out and rh_out.get("ok") else old_confirmed,
                error=str((rh_out or {}).get("reason") or (rh_out or {}).get("error") or "") or None,
                timing=(rh_out or {}).get("timing") if isinstance(rh_out, dict) else None,
            )
        except Exception:
            rh_out = {"ok": False, "error": "rehedge_amend_hook_failed"}
        snap = _timed_workspace_snapshot(workspace)
        if rh_out is not None:
            snap = {**snap, "real_rehedge_amend": rh_out}
            if rh_out.get("revert_price") or not rh_out.get("ok"):
                snap["chart_rollback"] = bool(rh_out.get("chart_rollback", not rh_out.get("ok")))
                snap["revert_price"] = rh_out.get("revert_price") or old_confirmed
        return {"success": bool(rh_out and rh_out.get("ok")), **snap}

    if kind == "drag" and exit_kind in ("long_tp", "short_sl", "short_tp", "long_sl"):
        from decimal import Decimal

        price = body.get("price")
        if price is None:
            return {
                "success": False,
                "error": "exit_drag_missing_price",
                "hlm": st,
                **workspace.snapshot(),
            }
        try:
            px = round_trade_price(sym, price)
        except ValueError:
            return {
                "success": False,
                "error": "instrument_meta_missing",
                "hlm": st,
                **workspace.snapshot(),
            }
        state = load_exit_state(setup_id, symbol=sym)
        if not state:
            sync_exit_levels(hlm_status(workspace, symbol=sym))
            state = load_exit_state(setup_id, symbol=sym)
        if not state:
            return {
                "success": False,
                "error": "exit_state_unavailable",
                "hlm": st,
                **workspace.snapshot(),
            }
        old_state = state
        old_confirmed: str | None = None
        try:
            from .hlm_live_store_v1 import live_setup_id_from_hedge
            from .hlm_live_real_be_exit_overlay_v1 import confirmed_exit_price
            from .hlm_live_real_store_v1 import load_real_session

            sid_probe = live_setup_id_from_hedge(setup_id)
            sess_probe = load_real_session(sym, sid_probe) or {}
            old_confirmed = confirmed_exit_price(sess_probe, exit_kind)
        except Exception:
            old_confirmed = None
        if old_confirmed is None:
            old_confirmed = (
                format(old_state.long_tp_price, "f") if exit_kind == "long_tp" and old_state.long_tp_price else None
            ) or (
                format(old_state.short_sl_price, "f") if exit_kind == "short_sl" and old_state.short_sl_price else None
            ) or (
                format(old_state.short_tp_price, "f") if exit_kind == "short_tp" and old_state.short_tp_price else None
            ) or (
                format(old_state.long_sl_price, "f") if exit_kind == "long_sl" and old_state.long_sl_price else None
            )
        if exit_kind == "long_tp":
            state = HlmExitLevelState(
                hedge_setup_id=setup_id,
                symbol=sym,
                long_tp_price=px,
                short_sl_price=state.short_sl_price,
                applied_revision=state.applied_revision,
                selected_exit="long_tp",
            )
        elif exit_kind == "short_sl":
            state = HlmExitLevelState(
                hedge_setup_id=setup_id,
                symbol=sym,
                long_tp_price=state.long_tp_price,
                short_sl_price=px,
                applied_revision=state.applied_revision,
                selected_exit="short_sl",
            )
        elif exit_kind == "short_tp":
            state = HlmExitLevelState(
                hedge_setup_id=setup_id,
                symbol=sym,
                long_tp_price=state.long_tp_price,
                short_sl_price=state.short_sl_price,
                short_tp_price=px,
                long_sl_price=state.long_sl_price,
                applied_revision=state.applied_revision,
                selected_exit="short_tp",
                initial_long_tp_price=state.initial_long_tp_price,
                initial_short_tp_price=state.initial_short_tp_price,
                dynamic_exits_armed=state.dynamic_exits_armed,
                setup_completed=state.setup_completed,
                deferred_disabled=state.deferred_disabled,
            )
        else:
            state = HlmExitLevelState(
                hedge_setup_id=setup_id,
                symbol=sym,
                long_tp_price=state.long_tp_price,
                short_sl_price=state.short_sl_price,
                short_tp_price=state.short_tp_price,
                long_sl_price=px,
                applied_revision=state.applied_revision,
                selected_exit="long_sl",
                initial_long_tp_price=state.initial_long_tp_price,
                initial_short_tp_price=state.initial_short_tp_price,
                dynamic_exits_armed=state.dynamic_exits_armed,
                setup_completed=state.setup_completed,
                deferred_disabled=state.deferred_disabled,
            )
        save_exit_state(state)
        st = sync_exit_levels(hlm_status(workspace, symbol=sym))
        if exit_orders_enabled():
            st = enrich_status_with_exit_orders(st, legs=(exit_kind,))
        real_exit: dict | None = None
        try:
            from .hlm_live_store_v1 import live_setup_id_from_hedge
            from .hlm_live_real_session_v1 import real_session_active
            from .hlm_live_service_v1 import live_real_exit_drag

            sid = live_setup_id_from_hedge(setup_id)
            if real_session_active(sym, sid):
                real_exit = live_real_exit_drag(
                    {"symbol": sym, "live_setup_id": sid, "leg": exit_kind, "price": format(px, "f")}
                )
        except Exception:
            real_exit = {"ok": False, "error": "real_exit_hook_failed"}
        success = bool(real_exit and real_exit.get("ok"))
        if real_exit is not None and real_exit.get("exchange_succeeded") is False:
            success = False
        snap = workspace.snapshot()
        if real_exit is not None:
            snap = {**snap, "real_exit_drag": real_exit}
            if not success:
                snap["chart_rollback"] = bool(real_exit.get("chart_rollback", True))
                snap["revert_price"] = real_exit.get("revert_price") or old_confirmed
                if old_confirmed is not None:
                    revert_px = Decimal(str(snap["revert_price"]))
                    if exit_kind == "long_tp":
                        save_exit_state(
                            HlmExitLevelState(
                                hedge_setup_id=setup_id,
                                symbol=sym,
                                long_tp_price=revert_px,
                                short_sl_price=old_state.short_sl_price,
                                applied_revision=old_state.applied_revision,
                                selected_exit=old_state.selected_exit,
                                initial_long_tp_price=old_state.initial_long_tp_price,
                                dynamic_exits_armed=old_state.dynamic_exits_armed,
                                setup_completed=old_state.setup_completed,
                                deferred_disabled=old_state.deferred_disabled,
                            )
                        )
                    elif exit_kind == "short_sl":
                        save_exit_state(
                            HlmExitLevelState(
                                hedge_setup_id=setup_id,
                                symbol=sym,
                                long_tp_price=old_state.long_tp_price,
                                short_sl_price=revert_px,
                                applied_revision=old_state.applied_revision,
                                selected_exit=old_state.selected_exit,
                                initial_long_tp_price=old_state.initial_long_tp_price,
                                dynamic_exits_armed=old_state.dynamic_exits_armed,
                                setup_completed=old_state.setup_completed,
                                deferred_disabled=old_state.deferred_disabled,
                            )
                        )
                    elif exit_kind == "short_tp":
                        save_exit_state(
                            HlmExitLevelState(
                                hedge_setup_id=setup_id,
                                symbol=sym,
                                long_tp_price=old_state.long_tp_price,
                                short_sl_price=old_state.short_sl_price,
                                short_tp_price=revert_px,
                                long_sl_price=old_state.long_sl_price,
                                applied_revision=old_state.applied_revision,
                                selected_exit=old_state.selected_exit,
                                initial_long_tp_price=old_state.initial_long_tp_price,
                                initial_short_tp_price=old_state.initial_short_tp_price,
                                dynamic_exits_armed=old_state.dynamic_exits_armed,
                                setup_completed=old_state.setup_completed,
                                deferred_disabled=old_state.deferred_disabled,
                            )
                        )
                    else:
                        save_exit_state(
                            HlmExitLevelState(
                                hedge_setup_id=setup_id,
                                symbol=sym,
                                long_tp_price=old_state.long_tp_price,
                                short_sl_price=old_state.short_sl_price,
                                short_tp_price=old_state.short_tp_price,
                                long_sl_price=revert_px,
                                applied_revision=old_state.applied_revision,
                                selected_exit=old_state.selected_exit,
                                initial_long_tp_price=old_state.initial_long_tp_price,
                                initial_short_tp_price=old_state.initial_short_tp_price,
                                dynamic_exits_armed=old_state.dynamic_exits_armed,
                                setup_completed=old_state.setup_completed,
                                deferred_disabled=old_state.deferred_disabled,
                            )
                        )
                    st = sync_exit_levels(hlm_status(workspace, symbol=sym))
        return {"success": success, "hlm": st, **snap}
    return workspace.snapshot()


def set_calculation_revision_for_tests(hedge_setup_id: str, symbol: str, revision: str) -> None:
    """Test helper: fake revision bump without changing positions."""
    state = load_exit_state(hedge_setup_id, symbol=symbol)
    if not state:
        return
    state = HlmExitLevelState(
        hedge_setup_id=hedge_setup_id,
        symbol=symbol.upper(),
        long_tp_price=state.long_tp_price,
        short_sl_price=state.short_sl_price,
        applied_revision=revision,
        selected_exit=state.selected_exit,
    )
    save_exit_state(state)