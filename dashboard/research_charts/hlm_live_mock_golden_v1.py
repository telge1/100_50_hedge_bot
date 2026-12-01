"""Golden ledger fills → mock WS payloads for worker accounting parity."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .hlm_live_execution_store_v1 import new_exec_id, new_order_id
from .hlm_live_mock_exchange_adapter_v1 import ACTION_WS_TAG
from .hlm_order_ownership_v1 import setup_order_link_id
from .hlm_setup_actions_v1 import (
    HEDGE_CLOSE_25,
    HEDGE_CLOSE_REST,
    HEDGE_FINAL_CLOSE,
    HEDGE_OPEN_50,
    MAIN_LONG_OPEN,
    RE_HEDGE_50,
)
from .hlm_setup_ledger_v1 import HlmSetupFill

_ACTION_HEDGE: dict[str, str] = {
    MAIN_LONG_OPEN: "main_long_open",
    HEDGE_OPEN_50: "hedge_open_50",
    HEDGE_CLOSE_25: "hedge_close_25",
    HEDGE_CLOSE_REST: "hedge_close_rest",
    RE_HEDGE_50: "re_hedge_50",
    HEDGE_FINAL_CLOSE: "hedge_final_close",
}


def ws_payloads_from_ledger_fill(fill: HlmSetupFill, *, setup_id: str) -> tuple[dict[str, Any], dict[str, Any]]:
    hedge_action = _ACTION_HEDGE.get(fill.action)
    if not hedge_action:
        raise ValueError(f"unsupported golden action {fill.action}")
    tag = ACTION_WS_TAG[hedge_action]
    link = setup_order_link_id(setup_id, tag)
    oid = fill.order_id or new_order_id()
    eid = fill.execution_id or new_exec_id()
    q = format(fill.qty, "f")
    px = format(fill.fill_price, "f")
    fast = {
        "topic": "execution.fast.linear",
        "data": [
            {
                "symbol": fill.symbol.upper(),
                "execId": eid,
                "orderId": oid,
                "orderLinkId": link,
                "side": fill.side,
                "execQty": q,
                "execPrice": px,
                "execType": "Trade",
                "execTime": "1700000001000",
            }
        ],
    }
    full_row: dict[str, Any] = {
        "symbol": fill.symbol.upper(),
        "execId": eid,
        "orderId": oid,
        "orderLinkId": link,
        "side": fill.side,
        "execQty": q,
        "execPrice": px,
        "execType": "Trade",
        "execTime": "1700000001000",
        "positionIdx": fill.position_idx,
        "feeCurrency": fill.fee_currency or "USDT",
    }
    if fill.fee is not None:
        full_row["execFee"] = format(fill.fee, "f")
    full = {"topic": "execution.linear", "data": [full_row]}
    return fast, full


def compare_accounting_to_golden(worker_acct: dict[str, Any], golden) -> dict[str, Any]:
    """Compare key fields; golden may be HlmAccountingState."""
    g = golden.to_dict() if hasattr(golden, "to_dict") else golden
    fields = (
        "long_qty",
        "short_qty",
        "long_avg",
        "short_avg",
        "realized_gross_pnl",
        "fees_paid",
        "fill_count",
    )
    mismatches: list[str] = []
    for f in fields:
        wv = worker_acct.get(f)
        gv = g.get(f)
        if wv is None and gv is None:
            continue
        if str(wv) != str(gv):
            mismatches.append(f"{f}: worker={wv} golden={gv}")
    return {"ok": not mismatches, "mismatches": mismatches}