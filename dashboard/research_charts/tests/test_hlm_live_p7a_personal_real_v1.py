"""P7A supplement — personal REAL test plumbing (gated, no live Bybit in CI)."""

from __future__ import annotations

import json

import pytest

from research_charts.hlm_live_exchange_snapshot_v1 import fixture_snapshot
from research_charts.hlm_live_qty_state_v1 import resolve_action_qty
from research_charts.hlm_live_real_audit_v1 import append_audit_event, audit_log_path
from fixed_cycle_hedge_bot.order_cancel_scope_v1 import cancel_symbol_orders_for_bot_safety


def test_adopt_existing_long_qty_rule():
    snap = fixture_snapshot(symbol="DOGEUSDT", planned_q0=100, variant="B", long_qty=100)
    snap.adopt_existing_long = True
    r = resolve_action_qty(hedge_action="main_long_open", trigger_direction="down", snap=snap)
    assert r.ok and r.rule == "adopted_existing_long"


def test_real_audit_append(tmp_path, monkeypatch):
    monkeypatch.setenv("HLM_LIVE_REAL_AUDIT_DIR", str(tmp_path))
    out = append_audit_event(
        symbol="DOGEUSDT",
        live_setup_id="hlm-doge-live",
        event_type="line_submit",
        payload={"order_link_id": "hlm-setup:hlm-doge:hedge-open-50", "order_id": "x1"},
    )
    path = audit_log_path(symbol="DOGEUSDT", live_setup_id="hlm-doge-live")
    assert path.is_file()
    rows = [json.loads(ln) for ln in path.read_text(encoding="utf-8").strip().split("\n")]
    assert rows[0]["event_type"] == "line_submit"
    assert out["ok"]


class _FakeOM:
    def __init__(self, orders):
        self._orders = list(orders)
        self.cancelled: list[str] = []
        self.cancel_all_called = False

    def fetch_open_orders(self, symbol, category="linear"):
        return list(self._orders)

    def cancel_order(self, order_id, *, symbol=None, category="linear"):
        self.cancelled.append(order_id)
        return True

    def cancel_all_orders(self, *, symbol, category="linear"):
        self.cancel_all_called = True
        from fixed_cycle_hedge_bot.order_cancel_scope_v1 import cancel_open_orders_preserving_hlm

        out = cancel_open_orders_preserving_hlm(self, symbol=symbol, category=category)
        return bool(out.get("ok"))


def test_order_manager_cancel_all_delegates_selective(monkeypatch, tmp_path):
    monkeypatch.setenv("HLM_DEV_USER_DATA_DIR", str(tmp_path))
    from fixed_cycle_hedge_bot.hlm_symbol_execution_guard_v1 import write_guard_symbol

    write_guard_symbol(symbol="DOGEUSDT", setup_id="hlm-doge", live_armed=True)
    orders = [
        {"orderId": "h1", "orderLinkId": "hlm-setup:hlm-doge:x"},
        {"orderId": "b1", "orderLinkId": "other"},
    ]
    om = _FakeOM(orders)
    ok = om.cancel_all_orders(symbol="DOGEUSDT")
    assert ok and om.cancelled == ["b1"]