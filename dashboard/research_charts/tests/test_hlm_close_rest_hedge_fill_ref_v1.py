"""Hedge Open REST execution VWAP reference for Close Rest."""

from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock

from research_charts.hlm_hedge_lifecycle_v1 import merge_lifecycle
from research_charts.hlm_live_close_rest_hedge_fill_ref_v1 import (
    CONFIRMED_HEDGE_FILL_SOURCE,
    fetch_hedge_open_fill_vwap_from_rest,
    try_persist_confirmed_hedge_open_fill_vwap,
    vwap_price_from_executions,
)


def test_vwap_weighted_average():
    rows = [
        {"execQty": "100", "execPrice": "0.04780"},
        {"execQty": "150", "execPrice": "0.04790"},
    ]
    px = vwap_price_from_executions(rows)
    assert px is not None
    expected = (Decimal("100") * Decimal("0.04780") + Decimal("150") * Decimal("0.04790")) / Decimal("250")
    assert abs(px - expected) < Decimal("0.0000001")


def test_fetch_vwap_by_order_id():
    om = MagicMock()
    om.fetch_execution_list_result.return_value = {
        "ok": True,
        "list": [
            {"orderId": "oid-1", "execQty": "250", "execPrice": "0.04786"},
            {"orderId": "oid-2", "execQty": "100", "execPrice": "0.05"},
        ],
    }

    class _Ex:
        def _om_or_load(self):
            return om

    out = fetch_hedge_open_fill_vwap_from_rest(_Ex(), symbol="DOGEUSDT", hedge_order_id="oid-1")
    assert out["ok"] is True
    assert out["price"] == Decimal("0.04786")


def test_persist_once_no_overwrite_with_short_avg():
    lifecycle = {
        **merge_lifecycle({}),
        "hedge_order_id": "oid-1",
        "confirmed_hedge_entry_price": "0.04786",
        "confirmed_hedge_entry_order_id": "oid-1",
        "confirmed_hedge_entry_price_source": CONFIRMED_HEDGE_FILL_SOURCE,
    }
    session_doc = {"order_map": {}}
    out = try_persist_confirmed_hedge_open_fill_vwap(
        session_doc=session_doc,
        lifecycle=lifecycle,
        executor=None,
        symbol="DOGEUSDT",
        persist=True,
    )
    assert out.get("skipped_fetch") is True
    assert lifecycle["confirmed_hedge_entry_price"] == "0.04786"


def test_missing_executor_blocker():
    lifecycle = {**merge_lifecycle({}), "hedge_order_id": "oid-1"}
    session_doc = {}
    out = try_persist_confirmed_hedge_open_fill_vwap(
        session_doc=session_doc,
        lifecycle=lifecycle,
        executor=None,
        symbol="DOGEUSDT",
        persist=True,
    )
    assert out["ok"] is False
    assert out.get("error") == "execution_list_unavailable"