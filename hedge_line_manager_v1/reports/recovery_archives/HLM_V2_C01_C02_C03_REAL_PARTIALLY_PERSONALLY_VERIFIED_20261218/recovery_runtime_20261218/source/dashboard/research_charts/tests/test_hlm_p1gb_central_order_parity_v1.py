"""P1G-B — HLM transport parity with Order Lab via CentralOrderOperations."""

from __future__ import annotations

import json

import pytest

from fixed_cycle_hedge_bot.order_manager import BybitOrderManager
from research_charts.hlm_central_order_ops_bridge_v1 import central_ops_for_order_manager, dispatch_prepared_order
from research_charts.hlm_live_p6_real_gate_v1 import real_execution_armed
from research_charts.hlm_live_real_execution_v1 import HlmLiveRealExecutor
from research_charts.hlm_order_ownership_v1 import setup_order_link_id


class _PostCaptureOM(BybitOrderManager):
    def __init__(self):
        super().__init__("", "")
        self.posts: list[tuple[str, dict]] = []

    def _post(self, path: str, body: str, timeout: int = 10):
        data = json.loads(body)
        self.posts.append((path, data))
        return {"retCode": 0, "retMsg": "OK", "result": {"orderId": "test-order-id"}}

    def place_limit_order(self, payload):
        return self._post("/v5/order/create", payload.to_json())

    def place_market_order(self, **kwargs):
        body = {
            "category": "linear",
            "symbol": kwargs["symbol"].upper(),
            "side": kwargs["side"],
            "orderType": "Market",
            "qty": f"{kwargs['qty']}",
            "positionIdx": kwargs["position_idx"],
            "timeInForce": "IOC",
        }
        if kwargs.get("order_link_id"):
            body["orderLinkId"] = kwargs["order_link_id"]
        return self._post("/v5/order/create", json.dumps(body))

    def fetch_open_orders(self, symbol, category="linear"):
        return []


@pytest.mark.parametrize(
    "prep,expected_keys",
    [
        (
            {
                "ok": True,
                "body": {
                    "side": "Buy",
                    "orderType": "Limit",
                    "qty": "400",
                    "price": "0.05363",
                    "positionIdx": 1,
                    "timeInForce": "GTC",
                },
            },
            ("orderType", "timeInForce", "positionIdx"),
        ),
        (
            {
                "ok": True,
                "body": {
                    "side": "Buy",
                    "orderType": "Market",
                    "qty": "400",
                    "positionIdx": 1,
                },
            },
            ("orderType", "timeInForce", "positionIdx"),
        ),
    ],
)
def test_central_ops_serializes_like_lab_refs(prep, expected_keys, monkeypatch):
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    om = _PostCaptureOM()
    link = setup_order_link_id("hlm-dogeusdt-baee881d", "main-long-open")
    ops = central_ops_for_order_manager(om)
    result = dispatch_prepared_order(ops, prep=prep, symbol="DOGEUSDT", order_link_id=link)
    assert result.exchange_success
    assert om.posts, "expected HTTP transport via _post"
    path, body = om.posts[0]
    assert path == "/v5/order/create"
    assert body["symbol"] == "DOGEUSDT"
    assert body["category"] == "linear"
    assert body["side"] == "Buy"
    for k in expected_keys:
        assert k in body
    assert body.get("orderLinkId") == link
    assert result.canonical_function
    assert "CentralOrderOperations" not in result.canonical_function
    assert "place_limit_order" in result.canonical_function or "place_market_order" in result.canonical_function


def test_short_stop_market_uses_post_not_limit_payload(monkeypatch):
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    om = _PostCaptureOM()
    link = setup_order_link_id("hlm-dogeusdt-baee881d", "hedge-open-50")
    prep = {
        "ok": True,
        "order_link_id": link,
        "body": {
            "side": "Sell",
            "orderType": "Market",
            "qty": "200",
            "positionIdx": 2,
            "triggerPrice": "0.055",
            "triggerDirection": 2,
            "triggerBy": "LastPrice",
        },
    }
    ex = HlmLiveRealExecutor(order_manager=om)
    out = ex.submit_prepared_order(prep, symbol="DOGEUSDT", setup_id="hlm-dogeusdt-baee881d")
    assert out.get("engine") == "order_engine.CentralOrderOperations"
    assert out.get("actual_exchange_writes") == 1
    assert om.posts
    body = om.posts[0][1]
    assert body["orderType"] == "Market"
    assert body["positionIdx"] == 2
    assert int(body["triggerDirection"]) == 2
    assert "triggerPrice" in body
    assert body.get("orderLinkId") == link


def test_limit_entry_exchange_accepted_does_not_open_live_session(monkeypatch):
    from research_charts.hlm_live_entry_submit_v1 import entry_allows_live_session

    assert entry_allows_live_session("EXCHANGE_ACCEPTED", adopt=False, entry_type="Limit") is False
    assert entry_allows_live_session("ORDER_CONFIRMED", adopt=False, entry_type="Limit") is True
    assert entry_allows_live_session("EXCHANGE_ACCEPTED", adopt=False, entry_type="Market") is True


def test_executor_blocked_when_not_armed(monkeypatch):
    monkeypatch.delenv("HLM_LIVE_REAL_WRITES", raising=False)
    assert not real_execution_armed()
    prep = {"ok": True, "body": {"side": "Buy", "qty": "1", "orderType": "Market", "positionIdx": 1}}
    out = HlmLiveRealExecutor(order_manager=_PostCaptureOM()).submit_prepared_order(
        prep, symbol="DOGEUSDT", setup_id="hlm-doge"
    )
    assert out.get("blocked")
    assert out.get("actual_exchange_writes") == 0