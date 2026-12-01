"""Dynamic exit preparation using existing E3/E4 modules (mock fills only)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .hlm_exit_sync_v1 import plan_dynamic_be_exit_sync
from .hlm_exit_trading_stop_v1 import build_e1_full_long_tp_trading_stop, build_e2_full_short_sl_trading_stop
from .hlm_live_gate_v1 import assert_live_execution_locked
from .hlm_setup_ledger_v1 import HlmSetupFill, replay_ledger


def prepare_dynamic_exits_from_mock_fills(
    *,
    fills: list[dict[str, Any]],
    hedge_setup_id: str,
    symbol: str,
    exit_levels: dict[str, Any] | None = None,
) -> dict[str, Any]:
    assert_live_execution_locked()
    sym = symbol.upper()
    parsed: list[HlmSetupFill] = []
    for row in fills:
        parsed.append(
            HlmSetupFill(
                hedge_setup_id=hedge_setup_id,
                symbol=sym,
                execution_id=str(row["execution_id"]),
                order_id=row.get("order_id"),
                order_link_id=row.get("order_link_id"),
                timestamp=str(row.get("timestamp") or ""),
                side=str(row.get("side") or ""),
                position_idx=int(row.get("position_idx") or 0),
                action=str(row["action"]),
                qty=Decimal(str(row["qty"])),
                fill_price=Decimal(str(row["fill_price"])),
                fee=Decimal(str(row["fee"])) if row.get("fee") is not None else None,
                fee_currency=str(row.get("fee_currency") or "USDT"),
                data_source="MOCK_EXCHANGE",
            )
        )
    acct = replay_ledger(parsed, hedge_setup_id=hedge_setup_id, symbol=sym, data_source="MOCK_EXCHANGE")
    sync = plan_dynamic_be_exit_sync(
        symbol=sym,
        setup_id=hedge_setup_id,
        accounting=acct,
        position_snapshot=None,
        calculated_at="mock",
        exit_levels=exit_levels,
        existing_legs={},
    )
    long_tp = build_e1_full_long_tp_trading_stop(
        symbol=sym,
        setup_id=hedge_setup_id,
        take_profit=Decimal(str(exit_levels.get("long_tp"))) if exit_levels and exit_levels.get("long_tp") else Decimal("1"),
    ) if exit_levels and exit_levels.get("long_tp") else None
    short_sl = build_e2_full_short_sl_trading_stop(
        symbol=sym,
        setup_id=hedge_setup_id,
        short_qty=acct.short_qty,
        stop_loss=Decimal(str(exit_levels.get("short_sl"))) if exit_levels and exit_levels.get("short_sl") else Decimal("1"),
    ) if exit_levels and exit_levels.get("short_sl") and acct.short_qty > 0 else None
    return {
        "ok": True,
        "prepare_only": True,
        "data_source": "MOCK_EXCHANGE",
        "accounting": acct.to_dict(),
        "dynamic_exit_sync": sync,
        "long_tp_prepare": long_tp,
        "short_sl_prepare": short_sl,
        "safety_blockers": ["F0G"] if short_sl else [],
        "exchange_writes": 0,
    }