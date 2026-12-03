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
        return {"ok": False, **block, "symbol": sym, "live_line_ref": line.get("live_line_ref")}
    old_px = Decimal(str(line.get("trigger_price_exchange") or line.get("trigger_price_raw") or "0"))
    line["trigger_price_raw"] = format(px_raw, "f")
    line["trigger_price_exchange"] = format(px_ex, "f")
    preview["revision"] = int(preview.get("revision") or 0) + 1
    preview["last_drag_at"] = _utc()
    preview["execution_locked"] = True
    preview["exchange_writes"] = 0

    line["exchange_status"] = EXECUTION_STATUS_REPLACING
    cr_plan = prepare_hedge_line_cancel_replace(
        preview=preview,
        line=line,
        old_trigger=old_px,
        new_trigger=px_ex,
        snap=snap,
        existing_order=body.get("existing_order") if isinstance(body.get("existing_order"), dict) else None,
    )
    rebuild_order_preparation(preview, body=body)
    preview["last_drag_cr_plan"] = cr_plan
    save_preview(preview, root=preview_root)
    return {
        "ok": True,
        "preview": preview,
        "updated_line": line,
        "cancel_replace_plan": cr_plan,
        "exchange_writes": 0,
    }