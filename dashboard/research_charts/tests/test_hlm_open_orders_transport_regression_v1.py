import time
from unittest.mock import patch

import pytest

from research_charts.hlm_v2_ws_rest_confirmation_bridge_v1 import (
    DashboardReadonlyRestTransport,
)
from research_charts import hlm_bybit_readonly_v1 as ro
from hlm.exchange.bybit.rest.port import _parse_open_orders_envelope

STAMP = 1798617289962

def read(bundle):
    with patch.object(ro, "fetch_open_orders", return_value=bundle):
        transport = DashboardReadonlyRestTransport(symbol="DOGEUSDT")
        envelope = transport.fetch_open_orders("DOGEUSDT")
        return envelope, _parse_open_orders_envelope(
            envelope,
            symbol="DOGEUSDT",
            fetched_at=time.monotonic(),
        )

@pytest.mark.parametrize("side,idx", [("Buy", 1), ("Sell", 2)])
def test_both_filters_and_timestamp(side, idx):
    rows = [
        {
            "orderId": "regular-1",
            "symbol": "DOGEUSDT",
            "side": side,
            "positionIdx": idx,
            "orderStatus": "New",
            "orderType": "Limit",
            "price": "0.047",
            "qty": "250",
            "cumExecQty": "0",
            "leavesQty": "250",
            "updatedTime": str(STAMP),
        },
        {
            "orderId": "hedge-1",
            "symbol": "DOGEUSDT",
            "side": side,
            "positionIdx": idx,
            "orderStatus": "Untriggered",
            "orderType": "Market",
            "stopOrderType": "Stop",
            "triggerPrice": "0.04634",
            "qty": "250",
            "cumExecQty": "0",
            "leavesQty": "250",
            "updatedTime": str(STAMP),
        },
    ]
    env, result = read({
        "ok": True,
        "orders": rows,
        "exchange_time_ms": STAMP,
    })
    assert env.ok
    assert result.ok, result.message
    assert result.exchange_time_ms == STAMP
    assert {o.order_id for o in result.orders} == {
        "regular-1", "hedge-1"
    }
    assert result.snapshot_complete
    assert result.pagination_complete

def test_confirmed_empty_book():
    _, result = read({
        "ok": True,
        "orders": [],
        "exchange_time_ms": STAMP,
    })
    assert result.ok, result.message
    assert not result.orders
    assert result.exchange_time_ms == STAMP

def test_incomplete_book_rejected():
    env, result = read({
        "ok": False,
        "reason": "open_orders_read_incomplete",
    })
    assert not env.ok
    assert not result.ok
    assert not result.snapshot_complete

def test_missing_timestamp_not_invented():
    _, result = read({
        "ok": True,
        "orders": [],
    })
    assert result.ok, result.message
    assert result.exchange_time_ms is None
