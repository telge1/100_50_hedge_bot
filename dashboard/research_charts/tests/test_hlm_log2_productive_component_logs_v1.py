"""LOG-2 — durable productive-path component log emission (isolated)."""

from __future__ import annotations

import json
import time
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from hlm.observability import ComponentId, configure_observability, shutdown_observability
from research_charts.hlm_central_state_snapshot_v1 import apply_central_state_snapshot_dual_write
from research_charts.hlm_hedge_lifecycle_v1 import HEDGE_FILLED, TP_ACTIVE, merge_lifecycle, persist_lifecycle
from research_charts.hlm_live_rehedge_execution_v1 import process_automatic_rehedge_v1
from research_charts.hlm_live_rehedge_qty_amend_v1 import process_rehedge_qty_amend_v1
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from research_charts.tests.test_hlm_p1hfld_real_hedge_dispatch_v1 import (
    _HedgeDispatchFakeOM,
    _patch_exchange,
    _pending_doc,
    _preview,
    _SID,
    _SYM,
    p1hfld_env,
)


def _read_json_lines(path) -> list[dict]:
    if not path.is_file():
        return []
    out: list[dict] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            out.append(json.loads(line))
    return out


def _wait_log(path, event_name: str, *, timeout_s: float = 3.0) -> list[dict]:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        rows = [r for r in _read_json_lines(path) if r.get("event_name") == event_name]
        if rows:
            return rows
        time.sleep(0.05)
    return []


@pytest.fixture
def log2_obs(tmp_path, monkeypatch):
    root = tmp_path / "hlm_obs"
    monkeypatch.setenv("HLM_OBSERVABILITY_LOG_ROOT", str(root))
    monkeypatch.setenv("HLM_OBSERVABILITY_ENABLE_FILES", "1")
    shutdown_observability()
    cfg = configure_observability(force=True)
    yield cfg
    shutdown_observability()


@pytest.fixture
def log2_trading_env(log2_obs, tmp_path, monkeypatch):
    apply_hlm_test_isolation(monkeypatch, tmp_path)
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_SCOPE", "initial_p1hfg")
    monkeypatch.setenv("HLM_REHEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_CLOSE_REST_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_LIVE_MOCK_EXECUTION", "1")
    monkeypatch.setenv("HLM_TRADE_COORDINATOR_ENFORCEMENT", "0")
    from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache

    clear_instrument_cache_for_tests()
    prime_instrument_cache(
        "DOGEUSDT",
        {"symbol": "DOGEUSDT", "tick_size": "0.00001", "qty_step": "1", "min_order_qty": "1", "price_scale": 5},
    )
    return log2_obs


def test_log2_strategy_hedge_open_from_worker_tick(log2_trading_env, p1hfld_env, monkeypatch):
    from research_charts.hlm_autonomous_worker_v1 import reconcile_owned_session
    from research_charts.hlm_live_real_store_v1 import save_real_session
    from research_charts.hlm_live_store_v1 import save_preview

    om = _HedgeDispatchFakeOM(long_qty="400", positions_shape="list")
    _patch_exchange(monkeypatch, om)
    save_real_session(_pending_doc(), root=p1hfld_env["real_exec"])
    save_preview(_preview(), root=p1hfld_env["preview"])
    hint = {"exec_id": "log2-hedge-exec", "exec_time": "1796395268437", "symbol": _SYM, "live_setup_id": _SID}
    reconcile_owned_session(_SYM, _SID, wake_hint=hint, exec_root=p1hfld_env["real_exec"])
    shutdown_observability()
    path = log2_trading_env.log_path_for(ComponentId.STRATEGY_HEDGE)
    rows = _wait_log(path, "hedge_open_decision")
    assert rows, path.read_text() if path.is_file() else "missing file"
    row = rows[0]
    assert row.get("inputs", {}).get("symbol") == _SYM
    assert row.get("result", {}).get("actual_exchange_writes", 0) >= 0


def test_log2_strategy_entry_initial_tp_via_obs_helper(log2_obs):
    """Worker initial TP uses strategy_entry.log (productive obs helper contract)."""
    from research_charts.hlm_productive_component_obs_v1 import obs_initial_long_tp_sync

    obs_initial_long_tp_sync(
        symbol=_SYM,
        live_setup_id=_SID,
        trade_generation=7,
        authorized=True,
        reason=None,
        submitted=True,
        actual_exchange_writes=1,
        initial_long_tp_price="0.05600",
    )
    shutdown_observability()
    path = log2_obs.log_path_for(ComponentId.STRATEGY_ENTRY)
    rows = _wait_log(path, "initial_long_tp_sync")
    assert rows[0]["decision"] in ("synced", "authorized")
    assert rows[0]["inputs"]["trade_generation"] == 7


def test_log2_rehedge_order_create_and_qty_amend(log2_trading_env, monkeypatch):
    preview = {
        "action_lines": [
            {"hedge_action": "hedge_close_25", "live_line_ref": "tp1", "trigger_price_exchange": "0.04400", "trigger_direction": "down"},
            {"hedge_action": "re_hedge_50", "live_line_ref": "rh1", "trigger_price_exchange": "0.04300", "trigger_direction": "down"},
        ]
    }
    doc = {
        "symbol": "DOGEUSDT",
        "live_setup_id": "hlm-doge-live",
        "trade_generation": 9,
        "real_session_active": True,
        "hedge_close_25_fill_confirmed": True,
        "order_map": {"tp1": {"hedge_action": "hedge_close_25", "order_id": "pt-1", "partial_tp_qty": "100"}},
        "hedge_lifecycle_p1hfg": {
            "hedge_cum_filled_qty": "200",
            "hedge_state": HEDGE_FILLED,
            "first_tp_done": False,
            "tp_state": TP_ACTIVE,
            "tp_ack": True,
            "tp_submitted_qty": "100",
        },
    }
    acc = SimpleNamespace(long_qty=Decimal("400"), short_qty=Decimal("200"))

    def _submit(prep):
        return {"ok": True, "actual_exchange_writes": 1, "confirm": {"conditional_confirmed": True, "order_id": "rh-new"}}

    monkeypatch.setattr(
        "research_charts.hlm_live_partial_tp_bind_v1.fetch_open_order_rows",
        lambda *a, **k: [{"orderId": "rh-new", "side": "Sell", "qty": "100", "triggerPrice": "0.04300"}],
    )
    process_automatic_rehedge_v1(
        symbol="DOGEUSDT",
        live_setup_id="hlm-doge-live",
        session_doc=doc,
        preview=preview,
        accounting=acc,
        executor=MagicMock(),
        submit_rehedge_fn=_submit,
    )
    shutdown_observability()
    rh_path = log2_trading_env.log_path_for(ComponentId.STRATEGY_REHEDGE)
    create_rows = _wait_log(rh_path, "rehedge_order_create")
    assert create_rows
    assert create_rows[0]["result"].get("qty_plan")
    assert create_rows[0]["inputs"]["trade_generation"] == 9

    doc2 = {
        **doc,
        "accounting": {"long_qty": "400", "short_qty": "0"},
        "order_map": {"rh1": {"hedge_action": "re_hedge_50", "order_id": "rh-1", "rehedge_qty": "100"}},
        "hedge_lifecycle_p1hfg": {
            "rehedge_state": "REHEDGE_ACTIVE",
            "close_rest_state": "CLOSE_REST_FILLED",
            "first_tp_done": True,
            "rehedge_submitted_qty": "100",
            "rehedge_order_id": "rh-1",
        },
    }

    def _amend(body):
        return {"ok": True, "actual_exchange_writes": 1, "confirm": {"confirmed": True}}

    configure_observability(force=True)
    process_rehedge_qty_amend_v1(
        symbol="DOGEUSDT",
        session_doc=doc2,
        preview=preview,
        accounting=SimpleNamespace(long_qty=Decimal("400"), short_qty=Decimal("0")),
        executor=MagicMock(),
        submit_qty_amend_fn=_amend,
        open_orders=[{"orderId": "rh-1", "side": "Sell", "qty": "100", "reduceOnly": False}],
        force_after_close_rest=True,
    )
    shutdown_observability()
    amend_rows = _wait_log(rh_path, "rehedge_qty_amend")
    assert amend_rows
    assert amend_rows[0]["result"].get("wanted_qty")


def test_log2_state_machine_dual_write_transition(log2_obs):
    doc = {
        "symbol": _SYM,
        "live_setup_id": _SID,
        "trade_generation": 3,
        "real_session_active": True,
        "hlm_main_state": "S0_IDLE",
        "accounting": {"long_qty": "400", "short_qty": "0"},
        "hedge_lifecycle_p1hfg": {
            "hedge_state": HEDGE_FILLED,
            "hedge_cum_filled_qty": "200",
            "tp_state": TP_ACTIVE,
            "first_tp_done": True,
        },
    }
    merge_lifecycle(doc)
    apply_central_state_snapshot_dual_write(doc)
    shutdown_observability()
    path = log2_obs.log_path_for(ComponentId.STATE_MACHINE)
    rows = _wait_log(path, "central_state_dual_write_transition")
    assert rows
    assert rows[0]["result"].get("main_state")
    assert rows[0]["inputs"].get("trade_generation") == 3


def test_log2_trading_manager_write_authorization(log2_trading_env):
    from hlm.core.trading_manager.coordinator_write_authorization import require_coordinator_write_authorization

    doc = {
        "symbol": "DOGEUSDT",
        "live_setup_id": "hlm-doge-live",
        "trade_generation": 5,
        "real_session_active": True,
        "hlm_main_state": "S3_LONG_CONFIRMED",
        "accounting": {"long_qty": "400", "short_qty": "0"},
    }
    require_coordinator_write_authorization(
        session_doc=doc,
        symbol="DOGEUSDT",
        live_setup_id="hlm-doge-live",
        action="HEDGE_OPEN_50",
        accounting_long=Decimal("400"),
        accounting_short=Decimal("0"),
        open_orders=[],
        open_orders_snapshot_ok=True,
        preview=_preview(),
        source_path="log2_test_gate",
        stage_pending=False,
    )
    shutdown_observability()
    path = log2_trading_env.log_path_for(ComponentId.TRADING_MANAGER)
    rows = _wait_log(path, "coordinator_write_authorization")
    assert rows
    assert rows[0]["inputs"]["source_path"] == "log2_test_gate"


def test_log2_logging_failure_does_not_break_rehedge_submit(log2_trading_env, monkeypatch):
    from hlm.observability import get_component_logger

    logger = get_component_logger(ComponentId.STRATEGY_REHEDGE)

    def _boom(*_a, **_k):
        raise RuntimeError("sink down")

    monkeypatch.setattr(logger, "log", _boom)
    preview = {
        "action_lines": [
            {"hedge_action": "hedge_close_25", "live_line_ref": "tp1", "trigger_price_exchange": "0.04400", "trigger_direction": "down"},
            {"hedge_action": "re_hedge_50", "live_line_ref": "rh1", "trigger_price_exchange": "0.04300", "trigger_direction": "down"},
        ]
    }
    doc = {
        "symbol": "DOGEUSDT",
        "live_setup_id": "hlm-doge-live",
        "real_session_active": True,
        "order_map": {"tp1": {"hedge_action": "hedge_close_25", "order_id": "pt-1", "partial_tp_qty": "100"}},
        "hedge_lifecycle_p1hfg": {
            "hedge_cum_filled_qty": "200",
            "hedge_state": HEDGE_FILLED,
            "tp_state": TP_ACTIVE,
            "tp_ack": True,
            "tp_submitted_qty": "100",
        },
    }
    out = process_automatic_rehedge_v1(
        symbol="DOGEUSDT",
        live_setup_id="hlm-doge-live",
        session_doc=doc,
        preview=preview,
        accounting=SimpleNamespace(long_qty=Decimal("400"), short_qty=Decimal("200")),
        executor=MagicMock(),
        submit_rehedge_fn=lambda prep: {"ok": True, "actual_exchange_writes": 1, "confirm": {"order_id": "x"}},
    )
    assert out.get("skipped") is False


def test_log2_close_rest_productive_path(log2_trading_env, monkeypatch):
    from research_charts.hlm_live_close_rest_execution_v1 import process_automatic_close_rest_v1

    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    entry = Decimal("0.04308")
    live_sid = "hlm-dogeusdt-x-live"
    doc = {
        "symbol": "DOGEUSDT",
        "live_setup_id": live_sid,
        "trade_generation": 11,
        "hedge_close_25_fill_confirmed": True,
        "real_session_active": True,
        "open_orders_snapshot_ok": True,
        "hedge_lifecycle_p1hfg": {
            "first_tp_done": True,
            "tp_ack": True,
            "tp_state": TP_ACTIVE,
            "hedge_state": HEDGE_FILLED,
            "hedge_order_id": "hedge-oid-1",
            "confirmed_hedge_entry_price": format(entry, "f"),
            "confirmed_hedge_entry_order_id": "hedge-oid-1",
            "confirmed_hedge_entry_price_source": "rest_execution_vwap",
            "confirmed_hedge_entry_final": True,
            "confirmed_hedge_entry_trade_generation": 11,
            "confirmed_hedge_entry_live_setup_id": live_sid,
        },
    }
    acc = SimpleNamespace(long_qty=Decimal("400"), short_qty=Decimal("100"))
    out = process_automatic_close_rest_v1(
        symbol="DOGEUSDT",
        live_setup_id=live_sid,
        session_doc=doc,
        accounting=acc,
        executor=MagicMock(),
        submit_close_rest_fn=lambda prep: {
            "ok": True,
            "actual_exchange_writes": 1,
            "confirm": {"conditional_confirmed": True, "order_id": "cr-1"},
        },
        partial_tp_fill_confirmed=True,
        preview={"strategy": {}},
    )
    assert out.get("skipped") is False
    shutdown_observability()
    path = log2_trading_env.log_path_for(ComponentId.STRATEGY_CLOSE_REST)
    rows = _wait_log(path, "close_rest_decision")
    assert rows
    assert rows[0]["result"].get("qty_plan") or rows[0]["result"].get("qty")


def test_log2_partial_tp_productive_p1hfg(log2_trading_env, monkeypatch):
    from research_charts.hlm_hedge_execution_v1 import process_p1hfg_tick

    monkeypatch.setenv("HLM_TRADE_COORDINATOR_ENFORCEMENT", "0")
    doc = {
        "symbol": "DOGEUSDT",
        "live_setup_id": _SID,
        "trade_generation": 12,
        "real_session_active": True,
        "open_orders_snapshot_ok": True,
        "hedge_lifecycle_p1hfg": {
            "hedge_state": HEDGE_FILLED,
            "hedge_cum_filled_qty": "200",
            "hedge_target_qty": "200",
            "first_tp_done": False,
        },
    }
    preview = _preview()
    acc = SimpleNamespace(long_qty=Decimal("400"), short_qty=Decimal("200"))

    def _submit_tp(prep):
        return {"ok": True, "actual_exchange_writes": 1, "confirm": {"order_id": "tp-1"}}

    process_p1hfg_tick(
        symbol="DOGEUSDT",
        live_setup_id=_SID,
        setup_id=_SID.replace("-live", ""),
        preview=preview,
        session_doc=doc,
        accounting=acc,
        executor=MagicMock(),
        submit_tp_fn=_submit_tp,
        submit_hedge_fn=MagicMock(return_value={"ok": False, "actual_exchange_writes": 0}),
        open_orders=[],
        open_orders_snapshot_ok=True,
    )
    shutdown_observability()
    path = log2_trading_env.log_path_for(ComponentId.STRATEGY_PARTIAL_TP)
    rows = _wait_log(path, "partial_tp_decision")
    assert rows


def test_log2_entry_submit_classified_productive(log2_trading_env):
    from research_charts.hlm_productive_component_obs_v1 import obs_entry_submit_classified

    obs_entry_submit_classified(
        symbol=_SYM,
        live_setup_id=_SID,
        entry_submit_status="ORDER_CONFIRMED",
        actual_exchange_writes=1,
        order_id="e1",
        order_link_id="lnk",
        trade_generation=2,
        source_path="log2_productive_entry_test",
    )
    shutdown_observability()
    path = log2_trading_env.log_path_for(ComponentId.STRATEGY_ENTRY)
    rows = _wait_log(path, "entry_submit_classified")
    assert rows[0]["inputs"]["entry_submit_status"] == "ORDER_CONFIRMED"


def test_log2_dynamic_be_break_even_productive_helper(log2_obs):
    from research_charts.hlm_productive_component_obs_v1 import obs_dynamic_be_exit_sync

    obs_dynamic_be_exit_sync(
        symbol=_SYM,
        live_setup_id=_SID,
        trade_generation=4,
        authorized=True,
        reason=None,
        actual_exchange_writes=0,
        skipped=True,
        skip_reason="skip_automatic_sync",
        combined_be={"be_price": "0.05"},
    )
    shutdown_observability()
    path = log2_obs.log_path_for(ComponentId.STRATEGY_BREAK_EVEN)
    rows = _wait_log(path, "dynamic_be_exit_sync")
    assert rows


def test_log1_hedge_line_submit_trace_regression(p1hfld_env, monkeypatch):
    from research_charts.hlm_autonomous_worker_v1 import reconcile_owned_session
    from research_charts.hlm_execution_trace_v1 import central_trace_path, flush_execution_trace_for_tests
    from research_charts.hlm_live_real_store_v1 import save_real_session
    from research_charts.hlm_live_store_v1 import save_preview

    trace_dir = p1hfld_env["ud"] / "trace"
    trace_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("HLM_EXECUTION_TRACE_MODE", "NORMAL")
    monkeypatch.setenv("HLM_EXECUTION_TRACE_DIR", str(trace_dir))
    om = _HedgeDispatchFakeOM(long_qty="400", positions_shape="list")
    _patch_exchange(monkeypatch, om)
    save_real_session(_pending_doc(), root=p1hfld_env["real_exec"])
    save_preview(_preview(), root=p1hfld_env["preview"])
    reconcile_owned_session(_SYM, _SID, wake_hint={"exec_id": "log1-regression"}, exec_root=p1hfld_env["real_exec"])
    flush_execution_trace_for_tests()
    path = central_trace_path(symbol=_SYM, live_setup_id=_SID)
    if path.parent != trace_dir:
        path = trace_dir / path.name
    types = {json.loads(line).get("event_type") for line in path.read_text(encoding="utf-8").splitlines() if line.strip()}
    assert "hedge_line_submit_timing" in types