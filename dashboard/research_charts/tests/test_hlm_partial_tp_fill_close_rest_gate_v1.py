"""Partial TP fill confirmation reaches coordinator close-rest gate (Fix 04)."""

from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from research_charts.hlm_central_state_snapshot_v1 import (
    CONFIRMED_ACTIVE,
    S7_PARTIAL_TP_COMPLETE,
    apply_central_state_snapshot_dual_write,
    derive_hlm_main_state,
)
from research_charts.hlm_hedge_lifecycle_v1 import HEDGE_FILLED, TP_ACTIVE
from research_charts.hlm_hedge_execution_v1 import process_p1hfg_tick
from research_charts.hlm_live_close_rest_execution_v1 import close_rest_execution_enabled


@pytest.fixture(autouse=True)
def _gates(monkeypatch):
    monkeypatch.setenv("HLM_TRADE_COORDINATOR_ENFORCEMENT", "1")
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_SCOPE", "initial_p1hfg")
    monkeypatch.setenv("HLM_CLOSE_REST_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_REHEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_LIVE_MOCK_EXECUTION", "1")


def _preview() -> dict:
    return {
        "symbol": "DOGEUSDT",
        "strategy": {
            "preparation_mode": "full_hedge",
            "planned_long_qty": "400",
            "close_rest_offset_pct": "-0.3",
            "close_rest_offset_pct_semantics": "signed_v2",
        },
        "action_lines": [
            {
                "live_line_ref": "tp-ref",
                "hedge_action": "hedge_close_25",
                "trigger_price_exchange": "0.05506",
                "trigger_direction": "up",
                "sim_drawing_id": "d-tp",
            },
            {
                "live_line_ref": "rh-ref",
                "hedge_action": "re_hedge_50",
                "trigger_price_exchange": "0.05480",
                "trigger_direction": "down",
                "sim_drawing_id": "d-rh",
            },
        ],
    }


def _session() -> dict:
    return {
        "symbol": "DOGEUSDT",
        "live_setup_id": "hlm-tp-fill-live",
        "trade_generation": 1,
        "real_session_active": True,
        "open_orders_snapshot_ok": True,
        "order_map": {
            "tp-ref": {"order_id": "tp-1", "hedge_action": "hedge_close_25", "partial_tp_qty": "100"},
            "rh-ref": {"order_id": "rh-1", "hedge_action": "re_hedge_50"},
        },
        "position_authority": {
            "source": "rest_position_snapshot",
            "data_validity": "valid",
            "freshness": "fresh",
            "long_state": CONFIRMED_ACTIVE,
            "short_state": CONFIRMED_ACTIVE,
            "observed_rest_long_qty": "400",
            "observed_rest_short_qty": "100",
            "snapshot_timestamp": 9_999_999_999.0,
            "symbol": "DOGEUSDT",
            "live_setup_id": "hlm-tp-fill-live",
            "trade_generation": 1,
        },
        "hedge_lifecycle_p1hfg": {
            "schema": "p1hfg_v1",
            "hedge_state": HEDGE_FILLED,
            "first_tp_done": True,
            "tp_ack": True,
            "tp_state": TP_ACTIVE,
            "tp_submitted_qty": "100",
            "rehedge_state": "REHEDGE_ACTIVE",
            "hedge_order_id": "hedge-oid-1",
            "confirmed_hedge_entry_price": "0.05567",
            "confirmed_hedge_entry_order_id": "hedge-oid-1",
            "confirmed_hedge_entry_price_source": "rest_execution_vwap",
            "confirmed_hedge_entry_final": True,
            "confirmed_hedge_entry_trade_generation": 1,
            "confirmed_hedge_entry_live_setup_id": "hlm-tp-fill-live",
        },
        "pending_intent": {"action_id": "pi-rh", "action": "RE_HEDGE_50", "status": "acked"},
    }


def test_partial_tp_fill_sync_authorizes_close_rest(monkeypatch):
    monkeypatch.setattr(
        "research_charts.hlm_hedge_cancel_position_confirm_v1.resolve_long_position_for_hedge_tick",
        lambda **kw: {
            "state": "CONFIRMED_ACTIVE",
            "long_qty": Decimal("400"),
            "short_qty": Decimal("100"),
        },
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_price_snapshot_v1.fetch_live_price_snapshot",
        lambda *a, **k: SimpleNamespace(last_price=Decimal("0.05545"), mark_price=Decimal("0.05545")),
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_partial_tp_bind_v1.fetch_open_order_rows",
        lambda *a, **k: [],
    )
    def _mutate(sym, sid, mutator, base_doc=None, **kwargs):
        doc = dict(base_doc or {})
        mutator(doc)
        return doc

    monkeypatch.setattr("research_charts.hlm_live_real_store_v1.mutate_real_session", _mutate)
    session = _session()
    cr_posts: list = []

    def _cr(prep):
        cr_posts.append(prep)
        return {
            "ok": True,
            "actual_exchange_writes": 1,
            "confirm": {"conditional_confirmed": True, "order_id": "cr-1"},
        }

    out = process_p1hfg_tick(
        symbol="DOGEUSDT",
        live_setup_id="hlm-tp-fill-live",
        setup_id="hlm-tp-fill",
        preview=_preview(),
        session_doc=session,
        accounting=SimpleNamespace(long_qty=Decimal("400"), short_qty=Decimal("100"), short_avg=Decimal("0.05567")),
        executor=MagicMock(),
        open_orders=[],
        open_orders_snapshot_ok=True,
        partial_tp_fill_confirmed=True,
        submit_close_rest_fn=_cr,
    )
    assert session.get("hedge_close_25_fill_confirmed") is True
    assert session["hedge_lifecycle_p1hfg"]["tp_state"] == "TP_FILLED"
    apply_central_state_snapshot_dual_write(session)
    main = derive_hlm_main_state(session, open_orders=[])
    assert main.get("main_state") in (S7_PARTIAL_TP_COMPLETE, "S8_HEDGE_CYCLE_ACTIVE"), main
    close_rest = out.get("close_rest") or {}
    if close_rest_execution_enabled():
        assert cr_posts, close_rest
    else:
        assert close_rest.get("reason") == "close_rest_execution_gate_off"