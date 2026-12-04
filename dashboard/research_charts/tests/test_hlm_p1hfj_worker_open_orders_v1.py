"""P1HF-J — worker passes fresh open orders into hedge cancel path."""

from __future__ import annotations

from decimal import Decimal
from unittest.mock import MagicMock, patch

import pytest

from research_charts.hlm_hedge_worker_snapshot_v1 import should_run_p1hfg_worker_tick
from research_charts.hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
from research_charts.hlm_order_ownership_v1 import compact_order_link_id


@pytest.fixture
def p1hfj_env(monkeypatch):
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_EXEC_ARMED", "1")


def _preview(setup: str = "hlm-dogeusdt-t") -> dict:
    return {
        "action_lines": [
            {"live_line_ref": "hedge-50", "hedge_action": "hedge_open_50"},
            {"live_line_ref": "close-25", "hedge_action": "hedge_close_25"},
        ],
        "exchange_snapshot_ref": {"variant": "B"},
    }


def test_should_run_cancel_on_long_flat_without_dependent_gate(p1hfj_env):
    setup = "hlm-dogeusdt-t"
    link = compact_order_link_id(setup, "hedge-open-50", generation=1)
    session = {
        "order_map": {
            LIVE_ENTRY_REF: {"order_id": "e1"},
            "hedge-50": {"order_id": "h1", "order_link_id": link},
        },
        "entry_order_link_generation": 1,
    }
    open_rows = [{"orderId": "h1", "orderLinkId": link, "orderStatus": "Untriggered"}]
    run, reason = should_run_p1hfg_worker_tick(
        allow_dependent=False,
        observe_only=False,
        hedge_gate_on=True,
        session_doc=session,
        preview=_preview(setup),
        open_orders=open_rows,
        setup_id=setup,
        long_qty_hint=Decimal("0"),
    )
    assert run is True
    assert reason == "cancel_on_long_flat"


def test_worker_tick_passes_open_orders_to_p1hfg(p1hfj_env, monkeypatch):
    from research_charts.hlm_live_real_worker_bridge_v1 import process_real_worker_tick

    captured: dict = {}

    def _fake_p1hfg(**kwargs):
        captured.update(kwargs)
        return {"ok": True, "actual_exchange_writes": 0, "skipped": True}

    monkeypatch.setattr(
        "research_charts.hlm_hedge_execution_v1.process_p1hfg_tick",
        _fake_p1hfg,
    )
    monkeypatch.setattr(
        "research_charts.hlm_hedge_execution_gate_v1.hedge_execution_writes_allowed",
        lambda: True,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_flat_position_reconcile_v1.maybe_flat_reconcile_at_worker_tick",
        lambda **kw: None,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_real_worker_bridge_v1.real_session_active",
        lambda sym, sid: True,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_real_worker_bridge_v1.load_real_session",
        lambda sym, sid: {
            "real_session_active": True,
            "entry_submit_status": "ORDER_CONFIRMED",
            "order_map": {},
        },
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_real_worker_bridge_v1.save_real_session",
        lambda doc: None,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_real_worker_bridge_v1.get_engine",
        lambda **kw: MagicMock(
            ensure_setup=lambda a, b: MagicMock(accounting=MagicMock(long_qty=Decimal("100"), short_qty=Decimal("0"), to_dict=lambda: {}), fills=[]),
            ingest_ws_message=lambda m: [],
        ),
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_real_worker_bridge_v1._start_ws_listener_if_needed",
        lambda: None,
    )
    fake_sess = MagicMock()
    fake_sess.executor = MagicMock()
    fake_sess.submit_line_order.return_value = {"ok": True, "actual_exchange_writes": 0}
    fake_sess.activate_deferred_orders.return_value = {"ok": True, "actual_exchange_writes": 0}
    monkeypatch.setattr(
        "research_charts.hlm_live_real_session_v1.HlmLiveRealSession.open",
        lambda *a, **k: fake_sess,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_store_v1.load_preview",
        lambda *a, **k: _preview(),
    )
    open_rows = [{"orderId": "1", "orderLinkId": "h:abc:1", "orderStatus": "New"}]
    process_real_worker_tick(
        symbol="DOGEUSDT",
        live_setup_id="hlm-dogeusdt-t-live",
        setup_id="hlm-dogeusdt-t",
        executor=MagicMock(),
        observe_only=False,
        open_orders=open_rows,
    )
    assert captured.get("open_orders") == open_rows