"""Exit line drag C&R — mock only, reuses E3 prepare."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .hlm_exit_cancel_replace_v1 import CancelReplaceContext, run_cancel_replace_prepare
from .hlm_exit_execution_gate_v1 import assert_exit_exchange_writes_forbidden
from .hlm_live_gate_v1 import assert_live_execution_locked, require_mock_execution_enabled


def prepare_exit_drag_mock(
    *,
    leg: str,
    symbol: str,
    setup_id: str,
    long_qty: Decimal,
    short_qty: Decimal,
    target_price: Decimal,
    existing_order_id: str | None = None,
) -> dict[str, Any]:
    require_mock_execution_enabled()
    assert_live_execution_locked()
    assert_exit_exchange_writes_forbidden()
    ctx = CancelReplaceContext(
        leg="long_tp" if leg == "long_tp" else "short_sl",
        symbol=symbol.upper(),
        setup_id=setup_id,
        target_price=target_price,
        long_qty=long_qty,
        short_qty=short_qty,
        existing_order_id=existing_order_id,
        order_link_id=None,
        order_status="New" if existing_order_id else None,
    )
    out = run_cancel_replace_prepare(ctx)
    out["mock_only"] = True
    out["actual_exchange_writes"] = 0
    return out