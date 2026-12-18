"""P1HE-GL — limit entry create confirm fast path (isolated fake exchange)."""

from __future__ import annotations

import json
import os
import time
from unittest.mock import MagicMock

import pytest

from fixed_cycle_hedge_bot.order_manager import BybitOrderManager, OrderPayload
from research_charts.hlm_live_entry_create_confirm_v1 import confirm_entry_limit_create
from research_charts.hlm_live_entry_submit_v1 import classify_entry_submit
from research_charts.hlm_live_p6_real_gate_v1 import real_execution_armed
from research_charts.hlm_live_real_execution_v1 import HlmLiveRealExecutor


class FakeLimitOM(BybitOrderManager):
    def __init__(self, *, open_delay_s: float = 0.0, status: str = "New") -> None:
        super().__init__("", "")
        self._open_delay_s = open_delay_s
        self._status = status
        self._open: list[dict] = []
        self._placed_at: float | None = None
        self.terminal_calls = 0

    def place_limit_order(self, payload: OrderPayload):
        self._placed_at = time.monotonic()
        body = json.loads(payload.to_json())
        row = {
            "orderId": "oid-1",
            "orderLinkId": str(body.get("orderLinkId") or ""),
            "orderStatus": self._status,
            "side": "Buy",
            "orderType": "Limit",
            "positionIdx": 1,
            "price": str(body.get("price") or ""),
            "qty": str(body.get("qty") or ""),
            "leavesQty": str(body.get("qty") or ""),
            "cumExecQty": "0",
            "symbol": "DOGEUSDT",
        }
        if self._open_delay_s <= 0:
            self._open = [row]
        else:
            self._open = []
            self._pending_row = row
        return {"retCode": 0, "result": {"orderId": "oid-1", "orderLinkId": row["orderLinkId"]}}

    def fetch_open_orders(self, symbol, category="linear"):
        if self._open_delay_s > 0 and self._placed_at is not None:
            if time.monotonic() - self._placed_at >= self._open_delay_s:
                if not self._open:
                    self._open = [getattr(self, "_pending_row")]
        return list(self._open)


def _limit_prep(link: str = "h:bb600d70:test:g1") -> dict:
    return {
        "ok": True,
        "order_link_id": link,
        "body": {
            "category": "linear",
            "symbol": "DOGEUSDT",
            "side": "Buy",
            "positionIdx": 1,
            "orderType": "Limit",
            "qty": "200",
            "price": "0.05459",
            "timeInForce": "GTC",
            "reduceOnly": False,
        },
    }


@pytest.fixture(autouse=True)
def _mock_exchange_guard(monkeypatch):
    for key in (
        "HLM_FORBID_LIVE_EXCHANGE_WRITES",
        "HLM_AUDIT_READ_ONLY",
        "HLM_DIAGNOSTIC_READ_ONLY",
    ):
        monkeypatch.delenv(key, raising=False)
    if os.environ.get("PYTEST_CURRENT_TEST"):
        monkeypatch.setenv("HLM_TEST_ALLOW_EXCHANGE_MOCK", "1")


@pytest.fixture
def armed(monkeypatch):
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    assert real_execution_armed()


def test_limit_create_new_confirmed_without_terminal_poll(armed, monkeypatch):
    terminal = MagicMock()
    monkeypatch.setattr(
        "research_charts.hlm_live_real_execution_v1.resolve_order_terminal",
        terminal,
    )
    om = FakeLimitOM()
    t0 = time.monotonic()
    out = HlmLiveRealExecutor(order_manager=om).submit_prepared_order(
        _limit_prep(), symbol="DOGEUSDT", setup_id="hlm-dogeusdt-baee881d"
    )
    elapsed = time.monotonic() - t0
    assert out.get("actual_exchange_writes") == 1
    assert out.get("confirm", {}).get("create_confirmed") is True
    assert out.get("confirm", {}).get("normalized_status") == "new"
    terminal.assert_not_called()
    assert elapsed < 2.5


def test_classify_exchange_accepted_on_create_confirm(armed):
    om = FakeLimitOM()
    out = HlmLiveRealExecutor(order_manager=om).submit_prepared_order(
        _limit_prep(), symbol="DOGEUSDT", setup_id="hlm-dogeusdt-baee881d"
    )
    status = classify_entry_submit(
        submit_out=out,
        adopt_existing_long=False,
        skip_entry=False,
        entry_type="Limit",
    )
    assert status == "EXCHANGE_ACCEPTED"


def test_delayed_open_order_visibility(armed):
    om = FakeLimitOM(open_delay_s=0.35)
    t0 = time.monotonic()
    out = HlmLiveRealExecutor(order_manager=om).submit_prepared_order(
        _limit_prep(), symbol="DOGEUSDT", setup_id="hlm-dogeusdt-baee881d"
    )
    assert time.monotonic() - t0 < 2.0
    assert out.get("confirm", {}).get("create_confirmed") is True


def test_unknown_when_open_never_appears(armed):
    class EmptyOM(FakeLimitOM):
        def fetch_open_orders(self, symbol, category="linear"):
            return []

    out = HlmLiveRealExecutor(order_manager=EmptyOM()).submit_prepared_order(
        _limit_prep(),
        symbol="DOGEUSDT",
        setup_id="hlm-dogeusdt-baee881d",
    )
    assert out.get("actual_exchange_writes") == 1
    assert out.get("confirm", {}).get("create_confirmed") is False
    status = classify_entry_submit(
        submit_out=out,
        adopt_existing_long=False,
        skip_entry=False,
        entry_type="Limit",
    )
    assert status == "UNKNOWN_RECONCILIATION_REQUIRED"


def test_filled_immediate_create(armed):
    class FilledOM(FakeLimitOM):
        def fetch_open_orders(self, symbol, category="linear"):
            return [
                {
                    "orderId": "oid-1",
                    "orderLinkId": "h:bb600d70:test:g1",
                    "orderStatus": "Filled",
                    "side": "Buy",
                    "positionIdx": 1,
                    "price": "0.05459",
                    "qty": "200",
                    "leavesQty": "0",
                    "cumExecQty": "200",
                    "symbol": "DOGEUSDT",
                }
            ]

    out = HlmLiveRealExecutor(order_manager=FilledOM()).submit_prepared_order(
        _limit_prep(), symbol="DOGEUSDT", setup_id="hlm-dogeusdt-baee881d"
    )
    status = classify_entry_submit(
        submit_out=out,
        adopt_existing_long=False,
        skip_entry=False,
        entry_type="Limit",
    )
    assert status == "ORDER_CONFIRMED"


def test_market_still_uses_terminal_wait(armed, monkeypatch):
    called = {"n": 0}

    def fake_terminal(*a, **k):
        called["n"] += 1
        return {"ok": True, "terminal_confirmed": True, "status": "Filled"}

    monkeypatch.setattr("research_charts.hlm_live_real_execution_v1.resolve_order_terminal", fake_terminal)

    class MktOM(BybitOrderManager):
        def __init__(self):
            super().__init__("", "")

        def place_market_order(self, **kwargs):
            return {"retCode": 0, "result": {"orderId": "m1"}}

        def fetch_open_orders(self, symbol, category="linear"):
            return []

    prep = {
        "ok": True,
        "order_link_id": "h:bb600d70:mkt:g1",
        "body": {"side": "Buy", "qty": "10", "orderType": "Market", "positionIdx": 1},
    }
    HlmLiveRealExecutor(order_manager=MktOM()).submit_prepared_order(
        prep, symbol="DOGEUSDT", setup_id="hlm-dogeusdt-baee881d"
    )
    assert called["n"] >= 1


def test_wrong_price_unknown(armed):
    om = FakeLimitOM()
    HlmLiveRealExecutor(order_manager=om).submit_prepared_order(
        _limit_prep(), symbol="DOGEUSDT", setup_id="hlm-dogeusdt-baee881d"
    )
    om._open[0]["price"] = "0.05000"  # noqa: SLF001
    conf = confirm_entry_limit_create(
        om,
        symbol="DOGEUSDT",
        order_id="oid-1",
        order_link_id="h:bb600d70:test:g1",
        expected_price="0.05459",
        expected_qty="200",
        timeout=0.25,
    )
    assert conf.get("create_confirmed") is False
    assert conf.get("status") == "UNKNOWN_RECONCILIATION_REQUIRED"