"""P7A — REAL execution chain gated (no live Bybit in CI)."""

from __future__ import annotations

import pytest

from research_charts.hlm_live_p6_real_gate_v1 import real_execution_armed
from research_charts.hlm_live_real_execution_v1 import HlmLiveRealExecutor
from research_charts.hlm_order_ownership_v1 import setup_order_link_id
from fixed_cycle_hedge_bot.order_cancel_scope_v1 import cancel_symbol_orders_for_bot_safety


class _FakeOM:
    def __init__(self, orders):
        self._orders = list(orders)
        self.cancelled: list[str] = []

    def fetch_open_orders(self, symbol, category="linear"):
        return list(self._orders)

    def cancel_order(self, order_id, *, symbol=None, category="linear"):
        self.cancelled.append(order_id)
        return True

    def cancel_all_orders(self, *, symbol, category="linear"):
        return True


def test_real_submit_blocked_without_consent(monkeypatch):
    monkeypatch.delenv("HLM_LIVE_REAL_WRITES", raising=False)
    monkeypatch.delenv("HLM_LIVE_USER_REAL_ARMED", raising=False)
    assert not real_execution_armed()
    prep = {
        "ok": True,
        "order_link_id": setup_order_link_id("hlm-doge", "hedge-open-50"),
        "body": {"side": "Sell", "qty": "50", "orderType": "Market"},
    }
    out = HlmLiveRealExecutor().submit_prepared_order(prep, symbol="DOGEUSDT", setup_id="hlm-doge")
    assert out.get("blocked") and out.get("actual_exchange_writes") == 0


def test_fixed_cycle_strategy_cancel_scope(monkeypatch, tmp_path):
    monkeypatch.setenv("HLM_DEV_USER_DATA_DIR", str(tmp_path))
    from fixed_cycle_hedge_bot.hlm_symbol_execution_guard_v1 import write_guard_symbol

    write_guard_symbol(symbol="DOGEUSDT", setup_id="hlm-doge", live_armed=True)
    orders = [
        {"orderId": "h1", "orderLinkId": "hlm-setup:hlm-doge:hedge-open-50"},
        {"orderId": "b1", "orderLinkId": "box-tp-1"},
    ]
    om = _FakeOM(orders)
    out = cancel_symbol_orders_for_bot_safety(om, symbol="DOGEUSDT")
    assert isinstance(out, dict)
    assert out.get("preserved_hlm_count") == 1
    assert om.cancelled == ["b1"]