"""P6 — cross-bot cancel scope (no network)."""

from __future__ import annotations

from fixed_cycle_hedge_bot.order_cancel_scope_v1 import (
    cancel_open_orders_preserving_hlm,
    is_hlm_managed_order_link,
    partition_open_orders,
)
from research_charts.hlm_cross_bot_cancel_scope_v1 import bot_safety_cancel_candidates, hlm_cancel_candidates
from research_charts.hlm_order_ownership_v1 import setup_order_link_id


class _FakeOM:
    def __init__(self, orders):
        self._orders = list(orders)
        self.cancelled: list[str] = []

    def fetch_open_orders(self, symbol, category="linear"):
        return list(self._orders)

    def cancel_order(self, order_id, *, symbol=None, category="linear"):
        self.cancelled.append(order_id)
        return True


def test_hlm_link_detection():
    assert is_hlm_managed_order_link("hlm-setup:abc:hedge-open-50")
    assert not is_hlm_managed_order_link("mlb-sync-1")


def test_bot_safety_preserves_hlm_orders():
    orders = [
        {"orderId": "1", "orderLinkId": setup_order_link_id("hlm-doge", "hedge-open-50")},
        {"orderId": "2", "orderLinkId": "mlb-foreign"},
    ]
    to_cancel, preserved = bot_safety_cancel_candidates(orders, preserve_hlm=True)
    assert len(preserved) == 1
    assert len(to_cancel) == 1
    assert to_cancel[0]["orderId"] == "2"


def test_hlm_only_cancels_own_setup():
    setup = "hlm-doge"
    orders = [
        {"orderId": "a", "orderLinkId": setup_order_link_id(setup, "hedge-open-50")},
        {"orderId": "b", "orderLinkId": setup_order_link_id("other", "hedge-open-50")},
    ]
    allowed, blocked = hlm_cancel_candidates(orders, setup_id=setup)
    assert len(allowed) == 1 and allowed[0]["orderId"] == "a"
    assert len(blocked) == 1


def test_selective_cancel_watchdog_path():
    orders = [
        {"orderId": "hlm-1", "orderLinkId": "hlm-setup:x:hedge-close-25"},
        {"orderId": "bot-1", "orderLinkId": "box-long-tp"},
    ]
    to_cancel, preserved = partition_open_orders(orders)
    assert len(preserved) == 1
    om = _FakeOM(orders)
    out = cancel_open_orders_preserving_hlm(om, symbol="DOGEUSDT")
    assert out["preserved_hlm_count"] == 1
    assert "bot-1" in om.cancelled
    assert "hlm-1" not in om.cancelled