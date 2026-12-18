"""P1A — Cancel/Replace safety (terminal cancel, LastPrice guard)."""

from __future__ import annotations

import time
from decimal import Decimal
from unittest.mock import MagicMock

import pytest

from research_charts.hlm_live_cr_safety_v1 import run_hedge_line_cancel_replace_safe, validate_trigger_for_write
from research_charts.hlm_live_order_terminal_v1 import resolve_order_terminal, _norm_status
from research_charts.hlm_live_price_snapshot_v1 import LivePriceSnapshot
from research_charts.hlm_live_trigger_guard_v1 import trigger_already_crossed, trigger_block_for_last_price


class _FakeOM:
    def __init__(self, *, open_rows=None, hist_rows=None):
        self._open = open_rows or []
        self._hist = hist_rows or []
        self.calls = 0

    def fetch_order_history(self, symbol, category="linear", order_id=None, order_link_id=None, limit=20):
        self.calls += 1
        return list(self._hist)

    def fetch_last_price(self, symbol, category="linear"):
        return 0.12

    def fetch_mark_price(self, symbol, category="linear"):
        return 0.119


def test_cancel_ack_without_terminal_timeout(monkeypatch):
    om = _FakeOM(open_rows=[], hist_rows=[])
    monkeypatch.setattr(
        "research_charts.hlm_live_order_terminal_v1.find_limit_order",
        None,
        raising=False,
    )
    out = resolve_order_terminal(om, symbol="DOGEUSDT", order_id="1", order_link_id=None, timeout=0.2, poll_sec=0.05)
    assert out["terminal_confirmed"] is False
    assert out["reason"] == "timeout_no_terminal_proof"


def test_terminal_cancel_via_history():
    om = _FakeOM(
        hist_rows=[
            {"orderId": "9", "orderStatus": "Cancelled", "cumExecQty": "0", "leavesQty": "0"},
        ]
    )
    out = resolve_order_terminal(om, symbol="DOGEUSDT", order_id="9", order_link_id=None, timeout=0.5, poll_sec=0.05)
    assert out.get("terminal_confirmed") is True
    assert out.get("cancelled") is True


def test_fill_during_cancel_blocks_replace():
    prices = LivePriceSnapshot(
        symbol="DOGEUSDT",
        last_price=Decimal("0.11"),
        mark_price=Decimal("0.11"),
        source="test",
        fetched_at=time.time(),
    )
    assert validate_trigger_for_write(
        trigger_price=Decimal("0.09"),
        trigger_direction="down",
        trigger_by="LastPrice",
        prices=prices,
    ) is None


def test_stale_last_blocks_writes():
    prices = LivePriceSnapshot(
        symbol="DOGEUSDT",
        last_price=Decimal("0.11"),
        mark_price=None,
        source="test",
        fetched_at=time.time() - 60,
        max_age_sec=30,
    )
    block = validate_trigger_for_write(
        trigger_price=Decimal("0.09"),
        trigger_direction="down",
        trigger_by="LastPrice",
        prices=prices,
    )
    assert block and block.get("error") == "stale_or_missing_last_price"


def test_lastprice_not_mark_substitute():
    assert trigger_already_crossed(
        trigger_price=Decimal("0.09"),
        trigger_direction="down",
        mark_price=Decimal("0.08"),
        last_price=None,
        trigger_by="LastPrice",
    ) is False
    block = trigger_block_for_last_price(
        trigger_price=Decimal("0.09"),
        trigger_direction="down",
        trigger_by="LastPrice",
        prices=LivePriceSnapshot("DOGEUSDT", None, Decimal("0.08"), "t", time.time()),
    )
    assert block and block.get("error") == "stale_or_missing_last_price"


def test_cr_in_flight_blocks_double_drag():
    preview = {
        "symbol": "DOGEUSDT",
        "live_setup_id": "x-live",
        "revision": 1,
        "strategy": {"planned_long_qty": "400"},
        "action_lines": [],
    }
    line = {"live_line_ref": "L1", "hedge_action": "hedge_open_50", "trigger_direction": "down"}
    doc = {"cr_state": {"in_flight": True}}
    ex = MagicMock()

    out = run_hedge_line_cancel_replace_safe(
        preview=preview,
        line=line,
        line_ref="L1",
        old_trigger=Decimal("0.1"),
        new_trigger=Decimal("0.095"),
        body={},
        order_id="1",
        order_link_id="l:1",
        executor=ex,
        symbol="DOGEUSDT",
        base_setup_id="x",
        submit_line_fn=MagicMock(),
        session_doc=doc,
        persist_session=lambda d: None,
    )
    assert out.get("reason") == "cr_already_in_flight"
    ex.cancel_setup_order.assert_not_called()


def test_cancel_ok_replace_failed_no_active_hedge(monkeypatch):
    preview = {
        "symbol": "DOGEUSDT",
        "live_setup_id": "hlm-doge-live",
        "revision": 1,
        "strategy": {"planned_long_qty": "400"},
        "action_lines": [
            {
                "live_line_ref": "L1",
                "hedge_action": "hedge_open_50",
                "trigger_direction": "down",
                "trigger_price_exchange": "0.10",
            }
        ],
    }
    line = preview["action_lines"][0]
    ex = MagicMock()
    ex._om_or_load.return_value = _FakeOM()
    ex.reconcile_positions.return_value = {"ok": True, "positions": {}}
    ex.cancel_setup_order.return_value = {
        "ok": True,
        "cancel_ack": True,
        "actual_exchange_writes": 1,
        "terminal_resolution": {
            "ok": True,
            "terminal_confirmed": True,
            "cancelled": True,
            "normalized_status": "cancelled",
        },
    }

    fresh = LivePriceSnapshot("DOGEUSDT", Decimal("0.11"), None, "t", time.time())
    stale = LivePriceSnapshot("DOGEUSDT", Decimal("0.08"), None, "t", time.time() - 120)
    calls = {"n": 0}

    def _prices(*a, **k):
        calls["n"] += 1
        # Pre-cancel fetch fresh; pre-replace fetch stale (P1B: 2s gate, two fetches per CR).
        return fresh if calls["n"] < 2 else stale

    monkeypatch.setattr("research_charts.hlm_live_cr_safety_v1.fetch_live_price_for_real_cr", _prices)
    monkeypatch.setattr("research_charts.hlm_live_cr_safety_v1.resolve_order_terminal", lambda *a, **k: ex.cancel_setup_order()["terminal_resolution"])

    out = run_hedge_line_cancel_replace_safe(
        preview=preview,
        line=line,
        line_ref="L1",
        old_trigger=Decimal("0.1"),
        new_trigger=Decimal("0.095"),
        body={
            "exchange_snapshot": {
                "long_qty": "400",
                "short_qty": "0",
                "last_price": "0.11",
                "variant": "B",
            }
        },
        order_id="99",
        order_link_id="l:hlm-doge:L1:hedge_open_50:1",
        executor=ex,
        symbol="DOGEUSDT",
        base_setup_id="hlm-doge",
        submit_line_fn=MagicMock(return_value={"ok": False}),
        session_doc={},
        persist_session=lambda d: None,
    )
    assert out.get("no_active_hedge_order") is True
    assert out.get("ok") is False
    assert out.get("reason") == "cancel_ok_replace_blocked"


def test_norm_status():
    assert _norm_status("PartiallyFilledCanceled") == "partiallyfilledcanceled"