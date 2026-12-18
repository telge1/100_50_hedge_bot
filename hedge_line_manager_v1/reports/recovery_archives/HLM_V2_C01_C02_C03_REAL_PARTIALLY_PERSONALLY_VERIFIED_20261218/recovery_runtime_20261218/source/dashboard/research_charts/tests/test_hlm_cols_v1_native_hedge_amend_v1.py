"""COLS V1 native hedge trigger amend — isolated fake exchange."""

from __future__ import annotations

import json
import os

import pytest

from fixed_cycle_hedge_bot.order_manager import BybitOrderManager


@pytest.fixture(autouse=True)
def _clear_exchange_write_forbid(monkeypatch):
    for key in ("HLM_FORBID_LIVE_EXCHANGE_WRITES", "HLM_AUDIT_READ_ONLY", "HLM_DIAGNOSTIC_READ_ONLY"):
        monkeypatch.delenv(key, raising=False)
    if os.environ.get("PYTEST_CURRENT_TEST") and os.environ.get("HLM_TEST_ISOLATION_ACTIVE") == "1":
        monkeypatch.setenv("HLM_TEST_ALLOW_EXCHANGE_MOCK", "1")


class _TriggerAmendOM(BybitOrderManager):
    def __init__(self) -> None:
        super().__init__("", "")
        self._open = [
            {
                "orderId": "hedge-1",
                "orderStatus": "Untriggered",
                "triggerPrice": "0.05000",
                "symbol": "DOGEUSDT",
            }
        ]
        self.amend_calls: list[dict] = []

    def _post(self, path: str, body: str, timeout: int = 10):
        data = json.loads(body)
        if path == "/v5/order/amend":
            self.amend_calls.append(data)
            oid = str(data.get("orderId") or "")
            tp = data.get("triggerPrice")
            for row in self._open:
                if str(row.get("orderId")) == oid and tp is not None:
                    row["triggerPrice"] = str(tp)
            return {"retCode": 0, "retMsg": "OK", "result": {"orderId": oid}}
        return {"retCode": 0, "retMsg": "OK", "result": {}}

    def fetch_open_orders(self, symbol, category="linear"):
        return list(self._open)


def test_amend_order_body_trigger_price():
    from order_engine.payload_builders import amend_order_body

    body = amend_order_body(symbol="DOGEUSDT", order_id="x", trigger_price="0.051")
    assert body["triggerPrice"] == "0.051"
    assert "price" not in body


def test_submit_hedge_trigger_amend_confirms(monkeypatch, tmp_path):
    monkeypatch.setenv("HLM_LIVE_REAL_EXEC_DATA_DIR", str(tmp_path / "exec"))
    monkeypatch.setenv("HLM_LIVE_PREVIEW_DATA_DIR", str(tmp_path / "preview"))
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.delenv("HLM_AUDIT_READ_ONLY", raising=False)

    from research_charts.hlm_live_real_execution_v1 import HlmLiveRealExecutor

    om = _TriggerAmendOM()
    ex = HlmLiveRealExecutor(order_manager=om)
    out = ex.submit_hedge_conditional_trigger_amend(
        symbol="DOGEUSDT",
        order_id="hedge-1",
        trigger_price="0.05200",
    )
    assert out.get("ok") is True
    assert out.get("actual_exchange_writes") == 1
    assert len(om.amend_calls) == 1
    assert om.amend_calls[0].get("triggerPrice") == "0.05200"
    assert "price" not in om.amend_calls[0]
    assert om._open[0]["triggerPrice"] == "0.05200"


def test_native_amend_service_routes_when_flag_on(monkeypatch, tmp_path):
    monkeypatch.setenv("HLM_HEDGE_STOP_NATIVE_AMEND", "1")
    from research_charts.hlm_cols_v1_feature_flags_v1 import hedge_stop_native_amend_enabled

    assert hedge_stop_native_amend_enabled() is True