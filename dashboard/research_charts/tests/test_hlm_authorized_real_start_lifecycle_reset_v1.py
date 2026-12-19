"""Authorized REAL START lifecycle reset — tg15-class stale terminal markers (mock only)."""

from __future__ import annotations

import copy
from decimal import Decimal

import pytest

from research_charts.hlm_central_post_fill_reconcile_v1 import STATUS_CONFIRMED
from research_charts.hlm_exit_phase_v1 import persist_initial_long_tp
from research_charts.hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
from research_charts.hlm_live_flat_position_reconcile_v1 import FLAT_RECONCILE_STATUS
from research_charts.hlm_live_real_clean_start_v1 import (
    assess_automatic_clean_start_before_real_trade,
    clear_active_trade_execution_state,
    initialize_authorized_real_start_lifecycle,
    prepare_automatic_clean_start_for_real_trade,
)
from research_charts.hlm_hedge_lifecycle_v1 import HEDGE_PREPARED
from research_charts.hlm_position_authority_v1 import CONFIRMED_ACTIVE, CONFIRMED_FLAT
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from research_charts.hlm_trade_coordinator_v1 import (
    ACTION_HEDGE_OPEN_50,
    ACTION_INITIAL_LONG_TP_SYNC,
    evaluate_trade_coordinator,
)
from src.hlm.core.state_machine.snapshot_derive import apply_central_state_snapshot_dual_write

_SYM = "DOGEUSDT"
_SID = "hlm-dogeusdt-baee881d-live"
_BASE = "hlm-dogeusdt-baee881d"
_PLANNED_QTY = "500"
_INITIAL_TP = "0.050666"
_HEDGE_REF = "ll-hedge-open"


def _preview(*, trade_generation: int = 15) -> dict:
    return {
        "symbol": _SYM,
        "live_setup_id": _SID,
        "revision": 3,
        "trade_generation": trade_generation,
        "strategy": {
            "planned_long_qty": _PLANNED_QTY,
            "entry_type": "Market",
            "preparation_mode": "full_hedge",
            "max_hedge_pct": 50,
            "initial_long_tp_price": _INITIAL_TP,
            "exit_phase": "initial",
        },
        "action_lines": [
            {
                "live_line_ref": _HEDGE_REF,
                "hedge_action": "hedge_open_50",
                "trigger_direction": "down",
                "trigger_price_exchange": "0.05000",
                "sim_drawing_id": "d-h",
            },
            {
                "live_line_ref": "ll-initial-tp",
                "hedge_action": "initial_long_tp",
                "trigger_price_exchange": _INITIAL_TP,
                "sim_drawing_id": "d-tp",
            },
        ],
        "exchange_snapshot_ref": {
            "symbol": _SYM,
            "last_price": "0.05045",
            "mark_price": "0.05045",
            "long_qty": _PLANNED_QTY,
            "short_qty": "0",
        },
    }


def _tg15_flat_disk_session(*, trade_generation: int = 14) -> dict:
    """Disk shape after prior flat reconcile; carries stale central snapshot (tg15 RCA)."""
    return {
        "symbol": _SYM,
        "live_setup_id": _SID,
        "trade_generation": trade_generation,
        "entry_order_link_generation": 6,
        "entry_submit_status": FLAT_RECONCILE_STATUS,
        "entry_terminal_outcome": "position_flat_externally",
        "entry_terminal_reconciled_at": "2026-12-19T10:00:00Z",
        "real_session_active": False,
        "pending_entry_session_active": False,
        "opening_writes_blocked": True,
        "hlm_exit_reconciliation_active": True,
        "hlm_main_state": "S9_EXIT_RECONCILIATION",
        "hlm_order_substates": {
            "schema": "p3_central_snapshot_v1",
            "entry": {
                "submit_status": FLAT_RECONCILE_STATUS,
                "substate": "ENTRY_POSITION_FLAT_RECONCILED",
            },
        },
        "terminal_entry_records": [{"archived_at": "2026-12-18T19:13:10Z", "outcome": "position_flat_externally"}],
        "order_map": {},
    }


def _apply_post_market_entry(
    sess: dict,
    *,
    trade_generation: int,
    retain_stale_exit_recon: bool = False,
) -> None:
    import time

    sess["trade_generation"] = trade_generation
    sess["real_session_active"] = True
    sess["entry_submit_status"] = "ORDER_CONFIRMED"
    sess["dynamic_exits_armed"] = False
    sess["setup_completed"] = False
    sess["order_map"] = {
        LIVE_ENTRY_REF: {
            "order_id": "61f5b5b4-de11-4443-ac45-0cb33770e4b0",
            "order_link_id": "h:bb600d70:af5e6ed2:g7",
            "exchange_status": "Filled",
        }
    }
    sess["confirmed_position_snapshot"] = {
        "schema": "hlm_confirmed_position_snapshot_v1",
        "status": STATUS_CONFIRMED,
        "symbol": _SYM,
        "live_setup_id": _SID,
        "trade_generation": trade_generation,
        "long_qty": _PLANNED_QTY,
        "short_qty": "0",
        "long_avg": "0.05045",
    }
    sess["hedge_lifecycle_p1hfg"] = {
        "schema": "p1hfg_v1",
        "hedge_state": HEDGE_PREPARED,
        "hedge_cum_filled_qty": "0",
        "blockers": [],
    }
    sess["position_authority"] = {
        "source": "rest_position_snapshot",
        "data_validity": "valid",
        "freshness": "fresh",
        "long_state": CONFIRMED_ACTIVE,
        "short_state": CONFIRMED_FLAT,
        "observed_rest_long_qty": _PLANNED_QTY,
        "observed_rest_short_qty": "0",
        "current_long_qty": _PLANNED_QTY,
        "current_short_qty": "0",
        "snapshot_timestamp": time.time(),
        "trade_generation": trade_generation,
    }
    if not retain_stale_exit_recon:
        sess.pop("hlm_exit_reconciliation_active", None)
        sess.pop("opening_writes_blocked", None)


def _coordinator_allowed(sess: dict, preview: dict) -> set[str]:
    coord = evaluate_trade_coordinator(
        session_doc=sess,
        symbol=_SYM,
        live_setup_id=_SID,
        accounting_long=Decimal(_PLANNED_QTY),
        accounting_short=Decimal("0"),
        open_orders=[],
        open_orders_snapshot_ok=True,
        preview=preview,
        source_path="test_authorized_real_start_lifecycle",
    )
    return {str(row.get("action") or "") for row in coord.get("allowed_actions") or []}


@pytest.fixture
def env(tmp_path, monkeypatch):
    apply_hlm_test_isolation(monkeypatch, tmp_path / "auth_real_start")
    from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache

    monkeypatch.setenv("HLM_TRADE_COORDINATOR_ENFORCEMENT", "1")
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_ENABLED", "1")
    clear_instrument_cache_for_tests()
    prime_instrument_cache(
        _SYM,
        {"symbol": _SYM, "tick_size": "0.00001", "qty_step": "1", "min_order_qty": "1", "price_scale": 5},
    )
    persist_initial_long_tp(hedge_setup_id=_BASE, symbol=_SYM, price=Decimal(_INITIAL_TP))
    yield


def test_tg15_class_s9_and_coordinator_denial_without_lifecycle_init(env):
    """Reproduce live failure: clear_active alone leaves flat/exit-recon → S9 blocks hedge/TP."""
    sess = copy.deepcopy(_tg15_flat_disk_session())
    clear_active_trade_execution_state(sess)
    assert sess.get("entry_submit_status") == FLAT_RECONCILE_STATUS
    assert sess.get("hlm_order_substates")
    _apply_post_market_entry(sess, trade_generation=15, retain_stale_exit_recon=True)
    assert sess.get("hlm_exit_reconciliation_active") is True
    assert (sess.get("hlm_order_substates") or {}).get("entry", {}).get("submit_status") == FLAT_RECONCILE_STATUS
    dw = apply_central_state_snapshot_dual_write(sess)
    assert dw.get("main_state") == "S9_EXIT_RECONCILIATION"
    preview = _preview(trade_generation=15)
    allowed = _coordinator_allowed(sess, preview)
    assert ACTION_HEDGE_OPEN_50 not in allowed
    assert ACTION_INITIAL_LONG_TP_SYNC not in allowed


def test_authorized_clean_start_enables_hedge_and_initial_tp_authorization(env):
    sess = copy.deepcopy(_tg15_flat_disk_session())
    preview = _preview(trade_generation=14)
    out = prepare_automatic_clean_start_for_real_trade(
        sess,
        preview,
        symbol=_SYM,
        live_setup_id=_SID,
        long_qty=Decimal("0"),
        short_qty=Decimal("0"),
        open_orders=[],
    )
    assert out.get("applied") is True
    cleaned = dict(out["session"])
    assert cleaned.get("entry_submit_status") is None
    assert "hlm_order_substates" not in cleaned
    assert cleaned.get("hlm_exit_reconciliation_active") is not True
    assert cleaned.get("opening_writes_blocked") is not True
    assert cleaned.get("terminal_entry_records")
    tg = int(cleaned.get("trade_generation") or 15)
    _apply_post_market_entry(cleaned, trade_generation=tg)
    dw = apply_central_state_snapshot_dual_write(cleaned)
    assert dw.get("main_state") != "S9_EXIT_RECONCILIATION"
    allowed = _coordinator_allowed(cleaned, preview)
    assert ACTION_HEDGE_OPEN_50 in allowed
    assert ACTION_INITIAL_LONG_TP_SYNC in allowed


def test_fresh_session_clean_start_pre_entry_shape(env):
    sess = {
        "symbol": _SYM,
        "live_setup_id": _SID,
        "trade_generation": 0,
        "entry_order_link_generation": 1,
        "real_session_active": False,
    }
    preview = _preview(trade_generation=0)
    out = prepare_automatic_clean_start_for_real_trade(
        sess,
        preview,
        symbol=_SYM,
        live_setup_id=_SID,
        long_qty=Decimal("0"),
        short_qty=Decimal("0"),
        open_orders=[],
    )
    assert out.get("applied") is True
    cleaned = out["session"]
    assert cleaned.get("entry_submit_status") is None


def test_active_session_still_blocks_clean_start_gate(env):
    sess = copy.deepcopy(_tg15_flat_disk_session())
    sess["real_session_active"] = True
    sess["entry_submit_status"] = "ORDER_CONFIRMED"
    gate = assess_automatic_clean_start_before_real_trade(
        sess,
        symbol=_SYM,
        live_setup_id=_SID,
        long_qty=Decimal("0"),
        short_qty=Decimal("0"),
        open_orders=[],
    )
    assert gate.get("blocked") is True
    assert gate.get("reason") == "real_session_active"


def test_two_consecutive_market_cycles_coordinator_allows_dependents(env):
    preview = _preview(trade_generation=0)
    sess: dict = copy.deepcopy(_tg15_flat_disk_session(trade_generation=0))
    sess["trade_generation"] = 0
    sess.pop("hlm_main_state", None)
    for cycle in range(2):
        out = prepare_automatic_clean_start_for_real_trade(
            sess,
            preview,
            symbol=_SYM,
            live_setup_id=_SID,
            long_qty=Decimal("0"),
            short_qty=Decimal("0"),
            open_orders=[],
        )
        assert out.get("applied") is True, cycle
        sess = dict(out["session"])
        tg = int(sess.get("trade_generation") or 1)
        _apply_post_market_entry(sess, trade_generation=tg)
        apply_central_state_snapshot_dual_write(sess)
        allowed = _coordinator_allowed(sess, preview)
        assert ACTION_HEDGE_OPEN_50 in allowed, cycle
        assert ACTION_INITIAL_LONG_TP_SYNC in allowed, cycle
        sess = _tg15_flat_disk_session(trade_generation=tg)
        sess["terminal_entry_records"] = [{"archived_at": "2026-12-19T11:04:56Z", "outcome": "position_flat_externally"}]


def test_limit_entry_preview_after_completed_trade_clean_start(env):
    preview = _preview(trade_generation=10)
    preview["strategy"]["entry_type"] = "Limit"
    preview["strategy"]["limit_price"] = "0.05040"
    sess = _tg15_flat_disk_session(trade_generation=10)
    out = prepare_automatic_clean_start_for_real_trade(
        sess,
        preview,
        symbol=_SYM,
        live_setup_id=_SID,
        long_qty=Decimal("0"),
        short_qty=Decimal("0"),
        open_orders=[],
    )
    assert out.get("applied") is True
    assert preview["strategy"]["entry_type"] == "Limit"
    cleaned = out["session"]
    assert cleaned.get("entry_submit_status") is None
    tg = int(cleaned.get("trade_generation") or 11)
    _apply_post_market_entry(cleaned, trade_generation=tg)
    allowed = _coordinator_allowed(cleaned, preview)
    assert ACTION_HEDGE_OPEN_50 in allowed
    assert ACTION_INITIAL_LONG_TP_SYNC in allowed


def test_initialize_not_used_outside_prepare_path(env):
    sess = copy.deepcopy(_tg15_flat_disk_session())
    cleared = initialize_authorized_real_start_lifecycle(sess)
    assert "entry_submit_status" in cleared
    assert sess.get("terminal_entry_records")