"""P1HF-G — initial hedge open 50% + first partial TP (isolated, no network)."""

from __future__ import annotations

from decimal import Decimal
from unittest.mock import MagicMock

import pytest

from research_charts.hlm_hedge_execution_gate_v1 import (
    hedge_execution_enabled,
    hedge_execution_status,
    hedge_execution_writes_allowed,
)
from research_charts.hlm_hedge_execution_v1 import (
    cancel_open_hedge_orders_plan,
    plan_p1hfg_hedge_open,
    process_p1hfg_tick,
    reconcile_orphan_short_without_long,
)
from research_charts.hlm_hedge_lifecycle_v1 import (
    HEDGE_TRIGGER_ALREADY_CROSSED,
    first_hedge_partial_tp_qty,
    net_initial_hedge_open_qty,
)
from research_charts.hlm_live_exchange_snapshot_v1 import LiveExchangeSnapshot
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation


_DOGE = {"symbol": "DOGEUSDT", "tick_size": "0.00001", "qty_step": "1", "min_order_qty": "1", "price_scale": 5}


@pytest.fixture
def p1hfg_env(tmp_path, monkeypatch):
    from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache

    apply_hlm_test_isolation(monkeypatch, tmp_path)
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setenv("HLM_LIVE_MOCK_EXECUTION", "1")
    clear_instrument_cache_for_tests()
    prime_instrument_cache("DOGEUSDT", _DOGE)
    yield tmp_path


def _snap(sym: str = "DOGEUSDT") -> LiveExchangeSnapshot:
    return LiveExchangeSnapshot(
        symbol=sym,
        data_source="TEST",
        variant="B",
        long_qty=Decimal("400"),
        short_qty=Decimal("0"),
        long_avg=None,
        short_avg=None,
        planned_q0=Decimal("400"),
        open_orders=[],
    )


def test_gate_default_off(monkeypatch):
    monkeypatch.delenv("HLM_HEDGE_EXECUTION_ENABLED", raising=False)
    assert hedge_execution_enabled() is False
    assert hedge_execution_writes_allowed() is False


def test_qty_math_full_and_partial_hedge():
    plan = net_initial_hedge_open_qty(long_qty=Decimal("400"), short_qty=Decimal("0"), snap=_snap(), order_map={})
    assert plan["ok"] is True
    assert plan["qty"] == Decimal("200")
    plan2 = net_initial_hedge_open_qty(long_qty=Decimal("200"), short_qty=Decimal("0"), snap=_snap(), order_map={})
    assert plan2["qty"] == Decimal("100")
    assert first_hedge_partial_tp_qty(Decimal("200"), step=Decimal("1")) == Decimal("100")
    assert first_hedge_partial_tp_qty(Decimal("100"), step=Decimal("1")) == Decimal("50")


def test_no_double_hedge_with_short_and_pending():
    snap = _snap()
    snap.open_orders = [
        {"orderId": "o1", "orderLinkId": "h:lnk", "side": "Sell", "qty": "50", "reduceOnly": False, "orderStatus": "New"}
    ]
    plan = net_initial_hedge_open_qty(
        long_qty=Decimal("400"),
        short_qty=Decimal("100"),
        snap=snap,
        order_map={"hedge-50": {"order_id": "o1", "order_link_id": "h:lnk"}},
    )
    assert plan["ok"] is True
    assert plan["qty"] == Decimal("50")


def test_automatic_hedge_open_submits_without_market_crossed_guard(p1hfg_env, monkeypatch):
    monkeypatch.setattr(
        "research_charts.hlm_live_order_prepare_v1.exchange_snapshot_for_preview",
        lambda preview, body: LiveExchangeSnapshot(
            symbol="DOGEUSDT",
            data_source="TEST",
            variant="B",
            long_qty=Decimal("400"),
            short_qty=Decimal("0"),
            long_avg=None,
            short_avg=None,
            planned_q0=Decimal("400"),
            open_orders=[],
            last_price=Decimal("0.08"),
        ),
    )
    preview = {
        "symbol": "DOGEUSDT",
        "revision": 1,
        "live_setup_id": "hlm-dogeusdt-t-live",
        "strategy": {"planned_long_qty": "400", "preparation_mode": "full_hedge"},
        "action_lines": [
            {
                "live_line_ref": "hedge-50",
                "hedge_action": "hedge_open_50",
                "trigger_direction": "down",
                "trigger_price_exchange": "0.10",
                "sim_drawing_id": "d1",
            },
            {
                "live_line_ref": "close-25",
                "hedge_action": "hedge_close_25",
                "trigger_direction": "up",
                "trigger_price_exchange": "0.12",
                "sim_drawing_id": "d2",
            },
        ],
    }
    session = {"order_map": {}}
    acc = MagicMock(long_qty=Decimal("400"), short_qty=Decimal("0"))

    out = process_p1hfg_tick(
        symbol="DOGEUSDT",
        live_setup_id="hlm-dogeusdt-t-live",
        setup_id="hlm-dogeusdt-t",
        preview=preview,
        session_doc=session,
        accounting=acc,
        fresh_positions_fn=lambda **kw: {"long_qty": "400", "short_qty": "0"},
        submit_hedge_fn=lambda live_line_ref: {"ok": True, "actual_exchange_writes": 1, "confirm": {"status": "New"}},
    )
    assert out["lifecycle"]["hedge_state"] != HEDGE_TRIGGER_ALREADY_CROSSED
    assert out["actual_exchange_writes"] == 1


def test_full_lifecycle_hedge_then_tp(p1hfg_env, monkeypatch):
    monkeypatch.setattr(
        "research_charts.hlm_live_order_prepare_v1.exchange_snapshot_for_preview",
        lambda preview, body: LiveExchangeSnapshot(
            symbol="DOGEUSDT",
            data_source="TEST",
            variant="B",
            long_qty=Decimal("400"),
            short_qty=Decimal("0"),
            long_avg=None,
            short_avg=None,
            planned_q0=Decimal("400"),
            open_orders=[],
            last_price=Decimal("0.15"),
        ),
    )
    preview = {
        "symbol": "DOGEUSDT",
        "revision": 1,
        "live_setup_id": "hlm-dogeusdt-t-live",
        "strategy": {"planned_long_qty": "400", "preparation_mode": "full_hedge"},
        "action_lines": [
            {
                "live_line_ref": "hedge-50",
                "hedge_action": "hedge_open_50",
                "trigger_direction": "down",
                "trigger_price_exchange": "0.09",
                "sim_drawing_id": "d1",
            },
            {
                "live_line_ref": "close-25",
                "hedge_action": "hedge_close_25",
                "trigger_direction": "up",
                "trigger_price_exchange": "0.11",
                "sim_drawing_id": "d2",
            },
        ],
    }
    session: dict = {"order_map": {}}
    writes = {"n": 0}

    def _hedge(**kw):
        writes["n"] += 1
        session["order_map"]["hedge-50"] = {"order_id": "h1", "order_link_id": "lnk-h"}
        return {"ok": True, "actual_exchange_writes": 1, "confirm": {"status": "New", "order_id": "h1"}}

    def _tp(**kw):
        writes["n"] += 1
        prep = kw["prep"]
        assert prep["body"]["tpSize"] == "100"
        assert prep["body"]["takeProfit"] == "0.11"
        assert prep["body"]["tpOrderType"] == "Market"
        return {"ok": True, "actual_exchange_writes": 1}

    acc = MagicMock(long_qty=Decimal("400"), short_qty=Decimal("0"))
    out1 = process_p1hfg_tick(
        symbol="DOGEUSDT",
        live_setup_id="hlm-dogeusdt-t-live",
        setup_id="hlm-dogeusdt-t",
        preview=preview,
        session_doc=session,
        accounting=acc,
        submit_hedge_fn=lambda live_line_ref: _hedge(live_line_ref=live_line_ref),
        submit_tp_fn=_tp,
    )
    assert out1["actual_exchange_writes"] == 1
    acc.short_qty = Decimal("200")
    out2 = process_p1hfg_tick(
        symbol="DOGEUSDT",
        live_setup_id="hlm-dogeusdt-t-live",
        setup_id="hlm-dogeusdt-t",
        preview=preview,
        session_doc=session,
        accounting=acc,
        submit_hedge_fn=lambda live_line_ref: _hedge(live_line_ref=live_line_ref),
        submit_tp_fn=_tp,
    )
    assert out2["lifecycle"]["first_tp_done"] is True
    assert writes["n"] == 2


def test_gate_off_zero_writes(p1hfg_env, monkeypatch):
    monkeypatch.delenv("HLM_HEDGE_EXECUTION_ENABLED", raising=False)
    out = process_p1hfg_tick(
        symbol="DOGEUSDT",
        live_setup_id="x-live",
        setup_id="x",
        preview={"symbol": "DOGEUSDT", "strategy": {"preparation_mode": "full_hedge"}, "action_lines": []},
        session_doc={},
        accounting=MagicMock(long_qty=Decimal("1"), short_qty=Decimal("0")),
    )
    assert out["reason"] == "hedge_execution_gate_off"
    assert out["actual_exchange_writes"] == 0


def test_no_long_no_hedge(p1hfg_env):
    out = process_p1hfg_tick(
        symbol="DOGEUSDT",
        live_setup_id="x-live",
        setup_id="x",
        preview={
            "symbol": "DOGEUSDT",
            "strategy": {"planned_long_qty": "100", "preparation_mode": "full_hedge"},
            "action_lines": [
                {"hedge_action": "hedge_open_50", "live_line_ref": "h", "sim_drawing_id": "d1", "trigger_price_exchange": "0.09"}
            ],
        },
        session_doc={},
        accounting=MagicMock(long_qty=Decimal("0"), short_qty=Decimal("0")),
    )
    assert out["reason"] == "no_confirmed_long"


def test_orphan_short_critical():
    lc = {}
    crit = reconcile_orphan_short_without_long(long_qty=Decimal("0"), short_qty=Decimal("5"), lifecycle=lc)
    assert crit["code"] == "SHORT_WITHOUT_LONG"


def test_entry_only_skipped(p1hfg_env):
    out = process_p1hfg_tick(
        symbol="DOGEUSDT",
        live_setup_id="x-live",
        setup_id="x",
        preview={"symbol": "DOGEUSDT", "strategy": {"preparation_mode": "entry_only"}, "action_lines": []},
        session_doc={},
        accounting=MagicMock(long_qty=Decimal("10"), short_qty=Decimal("0")),
    )
    assert out["reason"] == "entry_only_or_no_hedge_setup"


def test_observe_plan_includes_gate():
    st = hedge_execution_status()
    assert "hedge_execution_enabled" in st
    plan = plan_p1hfg_hedge_open(
        preview={
            "symbol": "DOGEUSDT",
            "strategy": {"planned_long_qty": "400"},
            "action_lines": [],
        },
        long_qty=Decimal("400"),
        short_qty=Decimal("0"),
    )
    assert plan["qty_plan"]["qty"] == "200"


def test_cancel_plan_lists_hedge_orders():
    from research_charts.hlm_order_ownership_v1 import compact_order_link_id

    setup = "hlm-dogeusdt-t"
    link = compact_order_link_id(setup, "hedge-open-50", generation=1)
    risky = cancel_open_hedge_orders_plan(
        session_doc={"order_map": {"hedge-50": {"order_link_id": link, "order_id": "9"}}},
        open_orders=[{"orderLinkId": link, "orderId": "9", "side": "Sell", "orderStatus": "New"}],
        setup_id=setup,
        preview={
            "action_lines": [
                {"live_line_ref": "hedge-50", "hedge_action": "hedge_open_50", "sim_drawing_id": "d1"}
            ]
        },
    )
    assert len(risky) == 1