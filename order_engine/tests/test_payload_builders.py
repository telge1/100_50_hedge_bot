from __future__ import annotations

import json

from order_engine.payload_builders import amend_order_body, long_limit_gtc, short_stop_market_conditional


def test_long_limit_gtc_payload():
    body = long_limit_gtc(symbol="DOGEUSDT", qty=400, price=0.05275, order_link_id="h:abc:def")
    assert body["timeInForce"] == "GTC"
    assert body["orderType"] == "Limit"
    assert body["positionIdx"] == 1
    assert len(body["orderLinkId"]) <= 36


def test_amend_order_body_optional_trigger_price():
    body = amend_order_body(symbol="DOGEUSDT", order_id="abc", trigger_price="0.051")
    assert body["triggerPrice"] == "0.051"
    assert body["orderId"] == "abc"


def test_short_stop_market_conditional():
    body = short_stop_market_conditional(
        symbol="DOGEUSDT",
        qty=200,
        trigger_price=0.05161,
        trigger_direction=2,
        position_idx=2,
    )
    assert body["triggerDirection"] == 2
    assert body["side"] == "Sell"
    assert body["orderType"] == "Market"
    assert "triggerPrice" in body


def test_order_link_id_rejected_over_36():
    import pytest
    from order_engine.canonical import OrderPayload

    with pytest.raises(ValueError, match="36"):
        OrderPayload(
            category="linear",
            symbol="DOGEUSDT",
            side="Buy",
            order_type="Limit",
            qty=1,
            price=1,
            order_link_id="x" * 37,
        ).to_json()


def test_result_exchange_success():
    from order_engine.result import exchange_success

    assert exchange_success({"retCode": 0})
    assert not exchange_success({"retCode": 10001})
    assert not exchange_success(None)