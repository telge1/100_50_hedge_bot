"""Mock preview action line add/delete (P5B V1)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .hlm_instrument_precision_v1 import round_trade_price
from .hlm_live_store_v1 import new_live_line_ref
from .hlm_live_gate_v1 import assert_live_execution_locked, require_mock_execution_enabled
from .hlm_live_mock_exchange_adapter_v1 import MockExchangeBook
from .hlm_live_order_prepare_v1 import rebuild_order_preparation


def add_action_line(
    preview: dict[str, Any],
    *,
    hedge_action: str,
    trigger_price: str,
    trigger_direction: str,
    mock_long_qty: Decimal,
    mock_short_qty: Decimal,
    mock_close_25_confirmed: bool = False,
) -> dict[str, Any]:
    require_mock_execution_enabled()
    assert_live_execution_locked()
    sym = str(preview.get("symbol") or "").upper()
    px = round_trade_price(sym, Decimal(str(trigger_price)))
    line = {
        "live_line_ref": new_live_line_ref(),
        "sim_drawing_id": f"mock-{new_live_line_ref()}",
        "hedge_action": hedge_action,
        "trigger_direction": trigger_direction,
        "trigger_price_exchange": format(px, "f"),
    }
    preview.setdefault("action_lines", []).append(line)
    preview["revision"] = int(preview.get("revision") or 0) + 1
    rebuild_order_preparation(
        preview,
        body={
            "readiness_variant": "B",
            "mock_long_qty": mock_long_qty,
            "mock_short_qty": mock_short_qty,
            "mock_close_25_confirmed": mock_close_25_confirmed,
        },
    )
    return {"ok": True, "line": line, "preview_revision": preview["revision"]}


def delete_action_line(
    preview: dict[str, Any],
    *,
    book: MockExchangeBook,
    live_line_ref: str,
    order_id: str | None,
    mock_long_qty: Decimal,
    mock_short_qty: Decimal,
    mock_close_25_confirmed: bool = False,
) -> dict[str, Any]:
    require_mock_execution_enabled()
    assert_live_execution_locked()
    lines = list(preview.get("action_lines") or [])
    target = None
    for i, row in enumerate(lines):
        if row.get("live_line_ref") == live_line_ref:
            target = i
            break
    if target is None:
        return {"ok": False, "error": "unknown_line"}
    cancel_out = None
    if order_id:
        cancel_out = book.cancel(order_id)
        if not cancel_out.get("ok") and cancel_out.get("error") == "order_already_filled":
            return {"ok": False, "blocked": True, "reason": "line_filled", "cancel": cancel_out}
    removed = lines.pop(target)
    preview["action_lines"] = lines
    preview["revision"] = int(preview.get("revision") or 0) + 1
    rebuild_order_preparation(
        preview,
        body={
            "readiness_variant": "B",
            "mock_long_qty": mock_long_qty,
            "mock_short_qty": mock_short_qty,
            "mock_close_25_confirmed": mock_close_25_confirmed,
        },
    )
    return {
        "ok": True,
        "removed_line": removed,
        "cancel": cancel_out,
        "no_auto_restore": True,
        "actual_exchange_writes": 0,
    }