"""LIVE preview config update on drag end — no exchange, SIM ledger untouched."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any

from .hlm_hedge_schema_v1 import HlmHedgeValidationError
from .hlm_instrument_precision_v1 import round_trade_price
from .hlm_live_drawing_ref_v1 import (
    assert_sim_source_drawing,
    drawing_id_from_overlay,
    resolve_preview_line,
)
from .hlm_live_gate_v1 import assert_live_execution_locked
from .hlm_live_hedge_line_drag_sync_v1 import prepare_hedge_line_cancel_replace
from .hlm_hedge_schema_v1 import EXECUTION_STATUS_REPLACING
from .hlm_live_order_prepare_v1 import exchange_snapshot_for_preview, rebuild_order_preparation
from .hlm_live_price_snapshot_v1 import fetch_live_price_snapshot
from .hlm_live_trigger_guard_v1 import trigger_block_for_last_price
from .hlm_live_store_v1 import _utc, save_preview


def preview_drag_update_price(
    session: Any,
    preview: dict[str, Any],
    body: dict[str, Any],
    *,
    preview_root,
) -> dict[str, Any]:
    assert_live_execution_locked()
    sym = str(preview.get("symbol") or "").upper()
    req_sym = str(body.get("symbol") or sym).upper()
    if req_sym != sym:
        raise HlmHedgeValidationError("symbol mismatch")
    expected_rev = body.get("revision")
    if expected_rev is not None and int(expected_rev) != int(preview.get("revision") or 0):
        raise HlmHedgeValidationError("stale preview revision")

    sim_id = str(body.get("sim_drawing_id") or "")
    if not sim_id and body.get("overlay_id"):
        sim_id = drawing_id_from_overlay(str(body.get("overlay_id")))
    line = resolve_preview_line(
        preview,
        live_line_ref=str(body.get("live_line_ref") or "") or None,
        sim_drawing_id=sim_id or None,
    )
    sim_id = str(line.get("sim_drawing_id") or "")
    assert_sim_source_drawing(session, drawing_id=sim_id, symbol=sym)

    raw = body.get("trigger_price") or body.get("price")
    if raw is None:
        raise HlmHedgeValidationError("trigger_price required")
    try:
        px_raw = Decimal(str(raw))
    except (InvalidOperation, ValueError) as exc:
        raise HlmHedgeValidationError("invalid trigger_price") from exc
    if px_raw <= 0:
        raise HlmHedgeValidationError("trigger_price must be positive")

    px_ex = round_trade_price(sym, px_raw)
    direction = str(line.get("trigger_direction") or "down")
    snap = exchange_snapshot_for_preview(preview, body)
    prices = fetch_live_price_snapshot(sym)
    if snap.last_price is not None:
        prices.last_price = snap.last_price
    block = trigger_block_for_last_price(
        trigger_price=px_ex,
        trigger_direction=direction,
        trigger_by="LastPrice",
        prices=prices,
    )
    if block:
        old_px = line.get("trigger_price_exchange") or line.get("trigger_price_raw")
        return {
            "ok": False,
            **block,
            "symbol": sym,
            "live_line_ref": line.get("live_line_ref"),
            "revert_price": old_px,
            "chart_rollback": True,
        }
    old_px = Decimal(str(line.get("trigger_price_exchange") or line.get("trigger_price_raw") or "0"))
    line["trigger_price_raw"] = format(px_raw, "f")
    line["trigger_price_exchange"] = format(px_ex, "f")
    preview["revision"] = int(preview.get("revision") or 0) + 1
    preview["last_drag_at"] = _utc()
    preview["execution_locked"] = True
    preview["exchange_writes"] = 0

    from .hlm_live_real_session_v1 import real_session_active

    sid = str(preview.get("live_setup_id") or "")
    if real_session_active(sym, sid):
        line["exchange_status"] = EXECUTION_STATUS_REPLACING
    else:
        from .hlm_hedge_schema_v1 import EXECUTION_STATUS_DRAFT

        line["exchange_status"] = EXECUTION_STATUS_DRAFT
    cr_plan = prepare_hedge_line_cancel_replace(
        preview=preview,
        line=line,
        old_trigger=old_px,
        new_trigger=px_ex,
        snap=snap,
        existing_order=body.get("existing_order") if isinstance(body.get("existing_order"), dict) else None,
    )
    from .hlm_live_preview_sync_v1 import rebuild_body_from_exchange_ref, sync_chart_hedge_hline_price
    from .hlm_live_finalize_v1 import FINALIZE_SYNC, finalize_preview_from_session
    from .hlm_live_sync_coordinator_v1 import schedule_full_validate

    chart_sync = sync_chart_hedge_hline_price(
        session, drawing_id=sim_id, symbol=sym, price_exchange=px_ex
    )
    rb = dict(body or {})
    rb.update(rebuild_body_from_exchange_ref(preview))
    sid = str(preview.get("live_setup_id") or "")
    if real_session_active(sym, sid):
        from .hlm_live_finalize_v1 import FINALIZE_FULL

        finalize_preview_from_session(session, preview, rb, FINALIZE_FULL, use_exchange_cache=False)
    else:
        finalize_preview_from_session(session, preview, rb, FINALIZE_SYNC)

        def _ws() -> Any:
            return session

        schedule_full_validate(sym, live_setup_id=sid, workspace_getter=_ws, reason="preview_drag")
    preview["last_drag_cr_plan"] = cr_plan
    preview["chart_line_unified"] = {
        "drawing_id": sim_id,
        "trigger_price_exchange": format(px_ex, "f"),
        "chart_sync": chart_sync,
        "sync_state": (preview.get("sync_state") or {}).get("status"),
    }
    save_preview(preview, root=preview_root)
    from .hlm_hedge_service_v1 import hlm_status
    from .hlm_live_service_v1 import validate_preview_doc

    validation = validate_preview_doc(preview, symbol=sym)
    from .hlm_live_close_rest_offset_v1 import close_rest_offset_status_for_preview

    out = {
        "ok": True,
        "preview": preview,
        "validation": validation,
        "updated_line": line,
        "cancel_replace_plan": cr_plan,
        "exchange_writes": 0,
        "chart_line_unified": preview["chart_line_unified"],
        "close_rest_offset": close_rest_offset_status_for_preview(preview, session=session),
    }
    try:
        ws_snap = session.snapshot()
        ws_snap["hlm"] = hlm_status(session, symbol=sym)
        out["workspace"] = ws_snap
    except Exception:
        pass
    return out