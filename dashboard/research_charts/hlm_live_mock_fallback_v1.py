"""Mock order place with DL-008 fallback restore (P5B)."""

from __future__ import annotations

from typing import Any

from .hlm_exit_decisions_v1 import plan_dl008_cancel_replace_recovery
from .hlm_live_mock_exchange_adapter_v1 import MockExchangeBook


def mock_place_with_fallback(
    book: MockExchangeBook,
    *,
    prepare: dict[str, Any],
    hedge_action: str,
    prior_protection: dict[str, Any] | None,
    leg: str = "long_tp",
    symbol: str,
    setup_id: str,
    long_qty,
    short_qty,
) -> dict[str, Any]:
    row = book.place_prepared(prepare, hedge_action=hedge_action)
    if row.get("ok"):
        return {"ok": True, "placed": row, "fallback": None, "actual_exchange_writes": 0}
    dl008 = plan_dl008_cancel_replace_recovery(
        symbol=symbol,
        setup_id=setup_id,
        leg=leg,
        prior_protection=prior_protection,
        cancel_succeeded=True,
        replace_rejected=True,
        replace_ok=False,
        exchange_status_unknown=False,
        long_qty=long_qty,
        short_qty=short_qty,
    )
    return {
        "ok": False,
        "placed": row,
        "fallback": dl008,
        "requires_reconcile": True,
        "actual_exchange_writes": 0,
    }