"""P7D — REAL fallback/emergency gated (no Bybit)."""

from __future__ import annotations

from decimal import Decimal

from research_charts.hlm_live_real_fallback_v1 import real_submit_prepared_with_fallback
from research_charts.hlm_live_real_execution_v1 import HlmLiveRealExecutor


class _FailOM:
    def place_market_order(self, **kwargs):
        return None

    def fetch_open_orders(self, symbol, category="linear"):
        return []

    def fetch_positions_direct(self, symbol):
        return []

    def cancel_order(self, *a, **k):
        return False

    def set_full_position_trading_stop(self, **kwargs):
        return None


def test_fallback_blocked_without_armed(monkeypatch):
    monkeypatch.delenv("HLM_LIVE_REAL_WRITES", raising=False)
    monkeypatch.delenv("HLM_LIVE_USER_REAL_ARMED", raising=False)
    ex = HlmLiveRealExecutor(order_manager=_FailOM())
    prep = {"ok": True, "order_link_id": "hlm-setup:hlm-doge:x", "body": {"side": "Sell", "qty": "1", "orderType": "Market"}}
    out = real_submit_prepared_with_fallback(
        ex,
        prep=prep,
        symbol="DOGEUSDT",
        setup_id="hlm-doge",
        live_setup_id="hlm-doge-live",
        long_qty=Decimal("100"),
        short_qty=Decimal("0"),
    )
    assert out.get("fallback_plan_only") and out.get("actual_exchange_writes") == 0