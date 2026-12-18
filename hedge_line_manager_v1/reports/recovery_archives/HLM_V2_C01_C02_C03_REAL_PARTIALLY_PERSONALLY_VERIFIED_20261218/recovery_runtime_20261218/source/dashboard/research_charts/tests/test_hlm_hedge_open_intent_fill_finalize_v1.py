"""Blocker fix 02 — HEDGE_OPEN_50 pending_intent completes on confirmed hedge fill."""

from __future__ import annotations

from decimal import Decimal
from unittest.mock import MagicMock

import pytest

from research_charts.hlm_hedge_execution_v1 import process_p1hfg_tick
from research_charts.hlm_hedge_lifecycle_v1 import HEDGE_FILLED, HEDGE_PENDING_TRIGGER
from research_charts.hlm_live_exchange_snapshot_v1 import LiveExchangeSnapshot
from research_charts.hlm_live_real_store_v1 import load_real_session, save_real_session
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from research_charts.hlm_trade_coordinator_v1 import (
    ACTION_HEDGE_CLOSE_25,
    ACTION_HEDGE_OPEN_50,
    finalize_hedge_open_pending_intent_on_hedge_filled,
    finalize_pending_intent_on_fill_confirmed,
    require_coordinator_write_authorization,
)


@pytest.fixture
def env(tmp_path, monkeypatch):
    paths = apply_hlm_test_isolation(monkeypatch, tmp_path)
    monkeypatch.setenv("HLM_TRADE_COORDINATOR_ENFORCEMENT", "1")
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_LIVE_MOCK_EXECUTION", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.delenv("HLM_FORBID_LIVE_EXCHANGE_WRITES", raising=False)
    from research_charts.hlm_instrument_precision_v1 import prime_instrument_cache

    prime_instrument_cache(
        "DOGEUSDT",
        {"symbol": "DOGEUSDT", "tick_size": "0.00001", "qty_step": "1", "min_order_qty": "1", "price_scale": 5},
    )
    return paths


def test_finalize_pending_intent_on_fill_shared_for_hedge_open(env):
    doc = {
        "trade_generation": 1,
        "pending_intent": {
            "action_id": "pi-hedge",
            "action": ACTION_HEDGE_OPEN_50,
            "status": "acked",
        },
    }
    fin = finalize_pending_intent_on_fill_confirmed(
        session_doc=doc,
        symbol="DOGEUSDT",
        live_setup_id="hlm-doge-h-live",
        action=ACTION_HEDGE_OPEN_50,
        order_id="h-oid-1",
    )
    assert fin is not None
    assert fin.get("status") == "completed"


def test_p1hfg_completes_hedge_intent_before_partial_tp(env, monkeypatch):
    monkeypatch.setattr(
        "research_charts.hlm_live_order_prepare_v1.exchange_snapshot_for_preview",
        lambda preview, body: LiveExchangeSnapshot(
            symbol="DOGEUSDT",
            data_source="TEST",
            variant="B",
            long_qty=Decimal("400"),
            short_qty=Decimal("200"),
            long_avg=None,
            short_avg=None,
            planned_q0=Decimal("400"),
            open_orders=[],
            last_price=Decimal("0.055"),
            mark_price=Decimal("0.055"),
        ),
    )
    tp_calls: list[dict] = []

    def _tp(prep, **kw):
        tp_calls.append(prep)
        return {"ok": True, "actual_exchange_writes": 1}

    doc = {
        "symbol": "DOGEUSDT",
        "live_setup_id": "hlm-doge-p1hfg-live",
        "trade_generation": 1,
        "real_session_active": True,
        "accounting": {"long_qty": "400", "short_qty": "200"},
        "hedge_lifecycle_p1hfg": {
            "schema": "p1hfg_v1",
            "hedge_state": HEDGE_PENDING_TRIGGER,
            "hedge_target_qty": "200",
            "hedge_cum_filled_qty": "0",
        },
        "pending_intent": {
            "action_id": "tc-HEDGE_OPEN_50-fix02",
            "action": ACTION_HEDGE_OPEN_50,
            "status": "acked",
        },
        "order_map": {"hedge-50": {"order_id": "h-oid-2", "order_link_id": "lnk-h"}},
    }
    save_real_session(doc)
    preview = {
        "symbol": "DOGEUSDT",
        "live_setup_id": "hlm-doge-p1hfg-live",
        "strategy": {"planned_long_qty": "400", "preparation_mode": "full_hedge"},
        "action_lines": [
            {
                "hedge_action": "hedge_open_50",
                "live_line_ref": "hedge-50",
                "sim_drawing_id": "d1",
                "trigger_direction": "down",
                "trigger_price_exchange": "0.05",
            },
            {
                "hedge_action": "hedge_close_25",
                "live_line_ref": "tp1",
                "sim_drawing_id": "d2",
                "trigger_direction": "up",
                "trigger_price_exchange": "0.06",
            },
        ],
    }
    out = process_p1hfg_tick(
        symbol="DOGEUSDT",
        live_setup_id="hlm-doge-p1hfg-live",
        setup_id="hlm-doge-p1hfg",
        preview=preview,
        session_doc=doc,
        accounting=MagicMock(long_qty=Decimal("400"), short_qty=Decimal("200")),
        executor=MagicMock(),
        open_orders=[],
        open_orders_snapshot_ok=True,
        submit_hedge_fn=MagicMock(return_value={"ok": True, "actual_exchange_writes": 0}),
        submit_tp_fn=_tp,
    )
    assert out.get("reason") != "coordinator_denied"
    assert tp_calls, "partial TP should dispatch after hedge intent completed"
    assert doc["hedge_lifecycle_p1hfg"].get("hedge_state") == HEDGE_FILLED
    assert doc["hedge_lifecycle_p1hfg"].get("first_tp_done") is True


def test_hedge_fill_helper_requires_full_target(env):
    doc = {
        "pending_intent": {"action_id": "x", "action": ACTION_HEDGE_OPEN_50, "status": "acked"},
    }
    lc = {"hedge_state": HEDGE_FILLED, "hedge_order_id": "h1"}
    fin = finalize_hedge_open_pending_intent_on_hedge_filled(
        session_doc=doc,
        symbol="DOGEUSDT",
        live_setup_id="hlm-doge-x-live",
        lifecycle=lc,
        hedge_line_ref="hedge-50",
        order_map={"hedge-50": {"order_id": "h1"}},
        short_qty=Decimal("100"),
        hedge_target_qty=Decimal("200"),
    )
    assert fin is None