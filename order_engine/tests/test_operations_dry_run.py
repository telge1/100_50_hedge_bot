from __future__ import annotations

from order_engine.canonical import BybitOrderManager
from order_engine.operations_v1 import CentralOrderOperations


def test_central_ops_dry_run_no_http():
    ops = CentralOrderOperations(BybitOrderManager("", ""), dry_run=True)
    out = ops.long_limit_gtc(symbol="DOGEUSDT", qty=400, price=0.05275, order_link_id="l:aa:bb")
    assert out.dry_run is True
    assert out.exchange_success is False
    assert out.request_body["timeInForce"] == "GTC"