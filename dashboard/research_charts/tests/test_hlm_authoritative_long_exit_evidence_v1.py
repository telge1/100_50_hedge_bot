"""Regression matrix C–G for authoritative long-exit confirmation (isolated)."""

from __future__ import annotations

from decimal import Decimal
from unittest.mock import MagicMock

import pytest

from research_charts.hlm_authoritative_long_exit_evidence_v1 import (
    authoritative_long_exit_confirmed,
    match_execution_for_long_exit,
    persist_authoritative_long_exit_evidence,
    reconcile_long_exit_from_order_history,
    reset_long_exit_accumulators,
)
from research_charts.hlm_fast_execution_v1 import HlmRawExecution
from research_charts.hlm_hedge_cancel_position_confirm_v1 import POSITION_STALE, resolve_long_position_for_hedge_tick
from research_charts.hlm_hedge_execution_v1 import process_p1hfg_tick
from research_charts.hlm_order_ownership_v1 import compact_order_link_id
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation


@pytest.fixture
def env(tmp_path, monkeypatch):
    apply_hlm_test_isolation(monkeypatch, tmp_path)
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setenv("HLM_LIVE_MOCK_EXECUTION", "1")
    reset_long_exit_accumulators()
    yield tmp_path


def _preview(*, q0: str = "500", setup: str = "hlm-dogeusdt-t") -> dict:
    return {
        "symbol": "DOGEUSDT",
        "bias": "LONG",
        "revision": 1,
        "live_setup_id": f"{setup}-live",
        "strategy": {"planned_long_qty": q0, "preparation_mode": "full_hedge"},
        "readiness": {"variant": "A", "data_source": "BYBIT_READONLY"},
        "action_lines": [
            {
                "live_line_ref": "hedge-50",
                "sim_drawing_id": "d-open",
                "hedge_action": "hedge_open_50",
                "trigger_direction": "down",
                "trigger_price_exchange": "0.0498",
            },
            {
                "live_line_ref": "close-25",
                "sim_drawing_id": "d-tp",
                "hedge_action": "hedge_close_25",
                "trigger_direction": "down",
                "trigger_price_exchange": "0.04592",
            },
        ],
    }


def _session(*, setup: str = "hlm-dogeusdt-t", gen: int = 1) -> dict:
    link = compact_order_link_id(setup, "hedge-open-50", generation=gen)
    return {
        "live_setup_id": f"{setup}-live",
        "entry_submit_status": "ORDER_CONFIRMED",
        "entry_order_link_generation": gen,
        "authoritative_entry_fill_evidence": {
            "exec_time_ms": 1_700_000_000_000,
            "generation": gen,
            "cum_exec_qty": "500",
        },
        "order_map": {"hedge-50": {"order_id": "h1", "order_link_id": link}},
        "hedge_lifecycle_p1hfg": {"hedge_state": "HEDGE_PENDING_TRIGGER", "hedge_order_id": "h1"},
    }


def _sell_raw(*, qty: str, pidx: int = 1, link: str = "", exec_id: str = "e1") -> HlmRawExecution:
    return HlmRawExecution(
        source="fast",
        symbol="DOGEUSDT",
        exec_id=exec_id,
        order_id="o1",
        order_link_id=link,
        side="Sell",
        exec_type="Trade",
        exec_qty=Decimal(qty),
        exec_price=Decimal("0.05"),
        exec_time="1700000100000",
        seq=1,
        position_idx=pidx,
        fee=None,
        fee_currency=None,
        is_maker=None,
        duplicate=False,
        ignored_reason=None,
        partial_label="NO",
        raw={},
    )


def test_c_partial_long_close_does_not_authorize_cancel(env):
    setup = "hlm-dogeusdt-t"
    preview = _preview()
    session = _session(setup=setup)
    link = session["order_map"]["hedge-50"]["order_link_id"]
    hedge_open = [{"orderId": "h1", "orderLinkId": link, "orderStatus": "Untriggered"}]
    match_execution_for_long_exit(
        _sell_raw(qty="200", link=compact_order_link_id(setup, "main-long-close", generation=1)),
        symbol="DOGEUSDT",
        live_setup_id=f"{setup}-live",
        session_doc=session,
        preview=preview,
    )
    ex = MagicMock()
    ex.reconcile_positions.return_value = {
        "ok": True,
        "positions": {"ok": True, "long": [{"size": "0", "positionIdx": 1}], "short": []},
    }
    assess = resolve_long_position_for_hedge_tick(
        symbol="DOGEUSDT",
        session_doc=session,
        preview=preview,
        accounting_long=Decimal("0"),
        accounting_short=Decimal("0"),
        fresh_positions_fn=None,
        executor=ex,
        open_orders=hedge_open,
        open_orders_snapshot_ok=True,
    )
    assert assess["state"] == POSITION_STALE
    assert assess.get("cancel_block_reason") == "hedge_cancel_blocked_partial_long_exit_only"
    assert not assess["allow_hedge_open_cancel"]


def test_d_stale_generation_exit_ignored(env):
    setup = "hlm-dogeusdt-t"
    preview = _preview()
    session = _session(setup=setup, gen=2)
    stale_link = compact_order_link_id(setup, "main-long-close", generation=1)
    v = match_execution_for_long_exit(
        _sell_raw(qty="500", link=stale_link),
        symbol="DOGEUSDT",
        live_setup_id=f"{setup}-live",
        session_doc=session,
        preview=preview,
    )
    assert not v.get("matched")
    ok, reason, _ = authoritative_long_exit_confirmed(
        session_doc=session, preview=preview, symbol="DOGEUSDT", executor=None
    )
    assert not ok
    assert reason == "hedge_cancel_blocked_no_authoritative_long_exit"


def test_missing_position_idx_without_link_rejected(env):
    setup = "hlm-dogeusdt-t"
    preview = _preview()
    session = _session(setup=setup)
    v = match_execution_for_long_exit(
        _sell_raw(qty="500", pidx=0, link="", exec_id="anon"),
        symbol="DOGEUSDT",
        live_setup_id=f"{setup}-live",
        session_doc=session,
        preview=preview,
    )
    assert not v.get("matched")


def test_e_hedge_sell_idx2_not_long_exit(env):
    setup = "hlm-dogeusdt-t"
    preview = _preview()
    session = _session(setup=setup)
    hedge_link = compact_order_link_id(setup, "hedge-open-50", generation=1)
    v = match_execution_for_long_exit(
        _sell_raw(qty="250", pidx=2, link=hedge_link),
        symbol="DOGEUSDT",
        live_setup_id=f"{setup}-live",
        session_doc=session,
        preview=preview,
    )
    assert not v.get("matched")


def test_f_missed_ws_exit_reconciled_from_history(env):
    setup = "hlm-dogeusdt-t"
    preview = _preview()
    session = _session(setup=setup)
    close_link = compact_order_link_id(setup, "main-long-close", generation=1)
    om = MagicMock()
    om.fetch_order_history.return_value = [
        {
            "orderId": "close-1",
            "orderLinkId": close_link,
            "symbol": "DOGEUSDT",
            "side": "Sell",
            "positionIdx": 1,
            "orderStatus": "Filled",
            "cumExecQty": "500",
            "updatedTime": "1700000005000",
        }
    ]
    ev = reconcile_long_exit_from_order_history(
        symbol="DOGEUSDT",
        session_doc=session,
        preview=preview,
        executor=om,
    )
    assert ev and ev.get("confirmed")
    ok, reason, _ = authoritative_long_exit_confirmed(
        session_doc=session,
        preview=preview,
        symbol="DOGEUSDT",
        executor=om,
        allow_history_reconcile=True,
    )
    assert ok
    assert reason == "authoritative_long_exit_session_evidence"


def test_g_restart_session_evidence_enables_cancel_without_ws(env):
    setup = "hlm-dogeusdt-t"
    preview = _preview(setup=setup)
    session = _session(setup=setup)
    persist_authoritative_long_exit_evidence(
        session,
        preview=preview,
        cum_exit_qty=Decimal("500"),
        entry_qty=Decimal("500"),
        exec_ids=["persisted"],
        last_exec_time_ms=9_000_000_000_000,
        via="persisted",
    )
    link = session["order_map"]["hedge-50"]["order_link_id"]
    ex = MagicMock()
    ex.reconcile_positions.return_value = {
        "ok": True,
        "positions": {"ok": True, "long": [], "short": []},
    }
    ex.cancel_setup_order.return_value = {
        "ok": True,
        "terminal_confirmed": True,
        "actual_exchange_writes": 1,
        "terminal": {"terminal_confirmed": True, "status": "Cancelled"},
    }
    out = process_p1hfg_tick(
        symbol="DOGEUSDT",
        live_setup_id=f"{setup}-live",
        setup_id=setup,
        preview=preview,
        session_doc=session,
        accounting=MagicMock(long_qty=Decimal("0"), short_qty=Decimal("0")),
        executor=ex,
        open_orders=[{"orderId": "h1", "orderLinkId": link, "orderStatus": "Untriggered"}],
        open_orders_snapshot_ok=True,
    )
    assert out.get("actual_exchange_writes") == 1
    ex.cancel_setup_order.assert_called_once()