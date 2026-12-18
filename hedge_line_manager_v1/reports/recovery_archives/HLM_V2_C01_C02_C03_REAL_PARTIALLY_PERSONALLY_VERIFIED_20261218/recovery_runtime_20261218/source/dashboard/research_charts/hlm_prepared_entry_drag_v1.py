"""PREPARED limit entry chart drag — SIM lab + LIVE preview, zero exchange writes."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any

from .hlm_hedge_schema_v1 import HlmHedgeValidationError
from .hlm_instrument_precision_v1 import round_trade_price
from .hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
from .hlm_live_gate_v1 import assert_live_execution_locked
from .hlm_live_pending_entry_v1 import pending_entry_session_active
from .hlm_live_price_snapshot_v1 import fetch_live_price_snapshot
from .hlm_live_real_session_v1 import real_session_active
from .hlm_live_real_store_v1 import load_real_session
from . import hlm_live_store_v1 as live_store
from .hlm_live_store_v1 import live_setup_id_from_hedge
from .hlm_live_trigger_guard_v1 import trigger_block_for_last_price
from .hlm_manual_sim_lab_v1 import estimate_entry, load_bundle, save_bundle
from .hlm_manual_sim_status_v1 import should_use_empty_pre_fill
from .hlm_setup_registry_v1 import setup_id_for_symbol


def real_operator_prepared_entry_drag(workspace: Any, body: dict[str, Any]) -> dict[str, Any]:
    """Prepared LONG limit drag for LIVE preview only (no SIM ledger writes)."""
    assert_live_execution_locked()
    sym = str(body.get("symbol") or workspace.symbol or "").upper()
    if not sym:
        raise HlmHedgeValidationError("symbol required")
    setup = str(body.get("hedge_setup_id") or setup_id_for_symbol(sym) or "")
    if not setup:
        raise HlmHedgeValidationError("hedge_setup_id required")
    raw = body.get("price") or body.get("limit_price") or body.get("trigger_price")
    if raw is None:
        return {"success": False, "error": "entry_drag_missing_price"}
    try:
        px_raw = Decimal(str(raw))
    except (InvalidOperation, ValueError) as exc:
        raise HlmHedgeValidationError("invalid price") from exc
    if px_raw <= 0:
        raise HlmHedgeValidationError("price must be positive")
    px_ex = round_trade_price(sym, px_raw)

    sid = live_setup_id_from_hedge(setup)
    sess_doc = load_real_session(sym, sid) or {}
    if (
        sess_doc.get("entry_submit_inflight")
        or sess_doc.get("entry_amend_inflight")
        or pending_entry_session_active(sess_doc)
        or real_session_active(sym, sid)
    ):
        return {"success": False, "error": "real_session_active", "exchange_writes": 0}

    preview_root = live_store.resolve_live_preview_dir()
    preview = live_store.load_preview(sym, sid, root=preview_root)
    if not preview or str(preview.get("status") or "") != "PREVIEW":
        return {"success": False, "error": "no_live_preview"}
    strat = dict(preview.get("strategy") or {})
    if str(strat.get("entry_type") or "Market").lower() != "limit":
        return {"success": False, "error": "not_limit_preview"}
    prices = fetch_live_price_snapshot(sym)
    block = trigger_block_for_last_price(
        trigger_price=px_ex,
        trigger_direction="down",
        trigger_by="LastPrice",
        prices=prices,
    )
    if block and not body.get("user_confirmed_immediate"):
        return {"success": False, **block, "confirm_required": True, "exchange_writes": 0}

    strat["limit_price"] = format(px_ex, "f")
    strat["limit_price_source"] = "real_operator"
    preview["strategy"] = strat
    for row in preview.get("action_lines") or []:
        if str(row.get("live_line_ref") or "") == LIVE_ENTRY_REF:
            row["trigger_price_raw"] = format(px_raw, "f")
            row["trigger_price_exchange"] = format(px_ex, "f")
    preview["revision"] = int(preview.get("revision") or 0) + 1
    preview["exchange_writes"] = 0
    from .hlm_live_order_prepare_v1 import rebuild_order_preparation

    rebuild_order_preparation(preview)
    live_store.save_preview(preview, root=preview_root)
    from .hlm_live_finalize_v1 import FINALIZE_SYNC, finalize_preview_from_session
    from .hlm_live_sync_coordinator_v1 import schedule_full_validate

    finalize_preview_from_session(workspace, preview, dict(body), FINALIZE_SYNC)

    def _ws() -> Any:
        return workspace

    schedule_full_validate(sym, live_setup_id=sid, workspace_getter=_ws, reason="real_prepared_entry_drag")
    from .hlm_live_service_v1 import validate_preview_doc

    validation = validate_preview_doc(preview, symbol=sym)
    from .hlm_hedge_service_v1 import hlm_status

    return {
        "success": True,
        "hlm": hlm_status(workspace, symbol=sym),
        "prepared_entry_drag": {
            "ok": True,
            "limit_price": format(px_ex, "f"),
            "lane": "real_operator",
            "exchange_writes": 0,
        },
        "preview": preview,
        "validation": validation,
        "exchange_writes": 0,
    }


def prepared_entry_limit_drag(workspace: Any, body: dict[str, Any]) -> dict[str, Any]:
    """Update prepared LONG limit from chart drag (hlm-exit:…:long_limit_prepared)."""
    assert_live_execution_locked()
    sym = str(body.get("symbol") or workspace.symbol or "").upper()
    if not sym:
        raise HlmHedgeValidationError("symbol required")
    setup = str(body.get("hedge_setup_id") or setup_id_for_symbol(sym) or "")
    if not setup:
        raise HlmHedgeValidationError("hedge_setup_id required")
    raw = body.get("price") or body.get("limit_price") or body.get("trigger_price")
    if raw is None:
        return {"success": False, "error": "entry_drag_missing_price"}
    try:
        px_raw = Decimal(str(raw))
    except (InvalidOperation, ValueError) as exc:
        raise HlmHedgeValidationError("invalid price") from exc
    if px_raw <= 0:
        raise HlmHedgeValidationError("price must be positive")
    px_ex = round_trade_price(sym, px_raw)

    sid = live_setup_id_from_hedge(setup)
    sess_doc = load_real_session(sym, sid) or {}
    if (
        sess_doc.get("entry_submit_inflight")
        or sess_doc.get("entry_amend_inflight")
        or pending_entry_session_active(sess_doc)
        or real_session_active(sym, sid)
    ):
        from .hlm_live_pending_entry_v1 import pending_entry_display_payload

        revert = None
        disp = pending_entry_display_payload(sess_doc, symbol=sym, live_setup_id=sid)
        if disp:
            revert = disp.get("limit_price") or disp.get("confirmed_limit_price")
        om_row = (sess_doc.get("order_map") or {}).get(LIVE_ENTRY_REF) or {}
        revert = (
            revert
            or om_row.get("confirmed_limit_price")
            or sess_doc.get("entry_limit_price_exchange")
            or om_row.get("price")
        )
        return {
            "success": False,
            "error": "stale_prepared_overlay_after_real_start",
            "reason": "use_real_entry_amend",
            "chart_rollback": True,
            "revert_price": revert,
            "overlay_role_expected": "long_limit_real",
            "exchange_writes": 0,
            "actual_exchange_writes": 0,
        }

    bundle = load_bundle(symbol=sym, hedge_setup_id=setup)
    if bundle is None or not should_use_empty_pre_fill(bundle):
        return {"success": False, "error": "not_prepared_entry_state"}
    pe = bundle.pending_entry or {}
    if str(pe.get("status") or "") != "PREPARED_SIM":
        return {"success": False, "error": "not_prepared_sim"}
    if str(pe.get("order_type") or "Limit") != "Limit":
        return {"success": False, "error": "only_limit_prepared_draggable"}

    qty = Decimal(str(pe.get("qty") or "0"))
    if qty <= 0:
        raise HlmHedgeValidationError("invalid prepared qty")

    prices = fetch_live_price_snapshot(sym)
    block = trigger_block_for_last_price(
        trigger_price=px_ex,
        trigger_direction="down",
        trigger_by="LastPrice",
        prices=prices,
    )
    if block and not body.get("user_confirmed_immediate"):
        return {"success": False, **block, "confirm_required": True, "exchange_writes": 0}

    est = estimate_entry(symbol=sym, qty=qty, price=px_ex)
    pe["limit_price"] = format(px_ex, "f")
    pe["assumed_fill_price"] = format(px_ex, "f")
    pe["input_price"] = est["input_price"]
    pe["price_normalized"] = est["price_normalized"]
    pe["estimated_notional"] = format(Decimal(str(est["estimated_notional"])), "f")
    pe["estimated_fee"] = format(Decimal(str(est["estimated_fee"])), "f")
    pe["fee_note"] = est["fee_note"]
    bundle.pending_entry = pe
    save_bundle(bundle)

    preview_out: dict[str, Any] | None = None
    validation: dict[str, Any] | None = None
    preview_root = live_store.resolve_live_preview_dir()
    preview = live_store.load_preview(sym, sid, root=preview_root)
    if preview and str(preview.get("status") or "") == "PREVIEW":
        strat = dict(preview.get("strategy") or {})
        if str(strat.get("entry_type") or "Market").lower() == "limit":
            strat["limit_price"] = format(px_ex, "f")
            preview["strategy"] = strat
        for row in preview.get("action_lines") or []:
            if str(row.get("live_line_ref") or "") == LIVE_ENTRY_REF:
                row["trigger_price_raw"] = format(px_raw, "f")
                row["trigger_price_exchange"] = format(px_ex, "f")
        preview["revision"] = int(preview.get("revision") or 0) + 1
        preview["exchange_writes"] = 0
        from .hlm_live_order_prepare_v1 import rebuild_order_preparation

        rebuild_order_preparation(preview)
        live_store.save_preview(preview, root=preview_root)
        from .hlm_live_finalize_v1 import FINALIZE_SYNC, finalize_preview_from_session
        from .hlm_live_sync_coordinator_v1 import schedule_full_validate

        finalize_preview_from_session(workspace, preview, dict(body), FINALIZE_SYNC)

        def _ws() -> Any:
            return workspace

        schedule_full_validate(sym, live_setup_id=sid, workspace_getter=_ws, reason="prepared_entry_drag")
        from .hlm_live_service_v1 import validate_preview_doc

        validation = validate_preview_doc(preview, symbol=sym)
        preview_out = preview

    from .hlm_hedge_service_v1 import hlm_status

    st = hlm_status(workspace, symbol=sym)
    out: dict[str, Any] = {
        "success": True,
        "hlm": st,
        "prepared_entry_drag": {
            "ok": True,
            "limit_price": format(px_ex, "f"),
            "pending_entry": pe,
            "exchange_writes": 0,
        },
        "exchange_writes": 0,
    }
    if preview_out is not None:
        out["preview"] = preview_out
    if validation is not None:
        out["validation"] = validation
    return out