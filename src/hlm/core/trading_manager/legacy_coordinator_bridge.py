"""Single allowlisted legacy import for trade coordinator evaluation (LEG-004)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any


def evaluate_trade_coordinator_legacy(
    *,
    session_doc: dict[str, Any],
    symbol: str,
    live_setup_id: str,
    accounting_long: Decimal | None = None,
    accounting_short: Decimal | None = None,
    open_orders: list[dict[str, Any]] | None = None,
    open_orders_snapshot_ok: bool = True,
    preview: dict[str, Any] | None = None,
    source_path: str = "coordinator",
) -> dict[str, Any]:
    from research_charts.hlm_trade_coordinator_v1 import evaluate_trade_coordinator

    return dict(
        evaluate_trade_coordinator(
            session_doc=session_doc,
            symbol=symbol,
            live_setup_id=live_setup_id,
            accounting_long=accounting_long,
            accounting_short=accounting_short,
            open_orders=open_orders,
            open_orders_snapshot_ok=open_orders_snapshot_ok,
            preview=preview,
            source_path=source_path,
        )
        or {}
    )