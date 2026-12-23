"""Central post-fill REST position reconciliation (no exchange writes)."""

from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock

import pytest

from research_charts.hlm_central_post_fill_reconcile_v1 import (
    STATUS_CONFIRMED,
    STATUS_MISMATCH,
    STATUS_PENDING,
    accounting_for_order_functions,
    collect_newly_applied_execution_ids,
    dependent_position_writes_blocked,
    reconcile_after_worker_fills,
)
from research_charts.hlm_combined_be_v1 import combined_be_price, compute_combined_be
from research_charts.hlm_hedge_execution_v1 import process_p1hfg_tick
from research_charts.hlm_position_authority_v1 import clear_position_authority_store
from research_charts.hlm_setup_ledger_v1 import HlmAccountingState, replay_ledger
from research_charts.hlm_simulation_accounting_v1 import fixture_doge_ref_a
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation


@pytest.fixture
def recon_env(tmp_path, monkeypatch):
    apply_hlm_test_isolation(monkeypatch, tmp_path)
    clear_position_authority_store()
    monkeypatch.setenv("HLM_AUDIT_READ_ONLY", "1")
    monkeypatch.setenv("HLM_FORBID_LIVE_EXCHANGE_WRITES", "1")
    yield


def _ledger(*, long: str = "10000", short: str = "5000") -> HlmAccountingState:
    fills = fixture_doge_ref_a(setup_id="hlm-test")
    st = replay_ledger(fills, hedge_setup_id="hlm-test", symbol="DOGEUSDT", data_source="TEST")
    if long != "10000" or short != "5000":
        st = HlmAccountingState(
            hedge_setup_id=st.hedge_setup_id,
            symbol=st.symbol,
            original_main_position_qty=st.original_main_position_qty,
            long_qty=Decimal(long),
            long_avg=Decimal("0.06") if Decimal(long) > 0 else None,
            short_qty=Decimal(short),
            short_avg=Decimal("0.058") if Decimal(short) > 0 else None,
            realized_gross_pnl=st.realized_gross_pnl,
            fees_paid=st.fees_paid,
            funding_net=st.funding_net,
            fill_count=st.fill_count,
            ledger_revision=st.ledger_revision,
            data_source=st.data_source,
            accounting_status="ok",
        )
    return st


def _mock_executor(*, long_qty: str, short_qty: str) -> MagicMock:
    ex = MagicMock()

    def _rec(symbol: str) -> dict:
        sym = symbol.upper()
        long_rows = (
            [{"symbol": sym, "positionIdx": 1, "size": long_qty, "avgPrice": "0.06", "side": "Buy"}]
            if Decimal(long_qty) > 0
            else []
        )
        short_rows = (
            [{"symbol": sym, "positionIdx": 2, "size": short_qty, "avgPrice": "0.058", "side": "Sell"}]
            if Decimal(short_qty) > 0
            else []
        )
        return {"ok": True, "positions": {"symbol": sym, "long": long_rows, "short": short_rows}}

    ex.reconcile_positions.side_effect = _rec
    return ex


def test_collect_applied_execution_ids_dedupes():
    rows = [
        {"applied": "applied", "exec_id": "e1"},
        {"applied": "duplicate", "exec_id": "e2"},
        {"applied": "applied", "exec_id": "e1"},
    ]
    assert collect_newly_applied_execution_ids(rows) == ["e1"]


def test_hedge_open_fill_triggers_rest_reconcile(recon_env):
    ledger = _ledger()
    session = {"symbol": "DOGEUSDT", "live_setup_id": "hlm-test-live", "trade_generation": 1}
    ex = _mock_executor(long_qty="10000", short_qty="5000")
    out = reconcile_after_worker_fills(
        symbol="DOGEUSDT",
        live_setup_id="hlm-test-live",
        session_doc=session,
        ledger=ledger,
        applied_execution_ids=["exec-hedge-1"],
        executor=ex,
    )
    assert out.get("confirmed") is True
    assert session["confirmed_position_snapshot"]["status"] == STATUS_CONFIRMED
    assert ex.reconcile_positions.call_count == 1
    assert session["confirmed_position_snapshot"]["last_applied_execution_ids"] == ["exec-hedge-1"]


def test_partial_tp_fill_scenario_reconcile(recon_env):
    ledger = _ledger(short="2500")
    session = {"symbol": "DOGEUSDT", "live_setup_id": "x-live", "trade_generation": 1}
    ex = _mock_executor(long_qty="10000", short_qty="2500")
    reconcile_after_worker_fills(
        symbol="DOGEUSDT",
        live_setup_id="x-live",
        session_doc=session,
        ledger=ledger,
        applied_execution_ids=["exec-pt"],
        executor=ex,
    )
    snap = session["confirmed_position_snapshot"]
    assert snap["short_qty"] == "2500"
    assert snap["status"] == STATUS_CONFIRMED


def test_snapshot_current_skip_trace_includes_block_diagnostics(recon_env, monkeypatch):
    ledger = _ledger()
    session = {"symbol": "DOGEUSDT", "live_setup_id": "x-live", "trade_generation": 1}
    ex = _mock_executor(long_qty="10000", short_qty="5000")
    traced: list[dict[str, Any]] = []

    def _capture_trace(*, stage: str, event_type: str, payload: dict, symbol: str | None = None, **_: Any) -> None:
        if event_type == "post_fill_rest_reconcile_started":
            traced.append(dict(payload))

    from research_charts import hlm_central_post_fill_reconcile_v1 as central_recon
    from hlm.reconciliation.reconciliation_runtime_ports import reconciliation_runtime_ports

    central_recon._wire_reconciliation_runtime_ports()
    ports = reconciliation_runtime_ports()
    monkeypatch.setattr(ports, "trace_execution", _capture_trace)

    reconcile_after_worker_fills(
        symbol="DOGEUSDT",
        live_setup_id="x-live",
        session_doc=session,
        ledger=ledger,
        applied_execution_ids=["e1"],
        executor=ex,
    )
    out2 = reconcile_after_worker_fills(
        symbol="DOGEUSDT",
        live_setup_id="x-live",
        session_doc=session,
        ledger=ledger,
        applied_execution_ids=[],
        executor=ex,
        reconcile_trace_diagnostics={
            "startup_authority_pending": False,
            "block_snapshot_current": False,
            "new_execution_ids_count": 0,
        },
    )
    assert out2.get("reason") == "snapshot_current"
    skip_events = [p for p in traced if p.get("reconcile_skipped")]
    assert skip_events
    last = skip_events[-1]
    assert last["startup_authority_pending"] is False
    assert last["block_snapshot_current"] is False
    assert last["skip_or_reconcile_reason"] == "snapshot_current"
    assert last["new_execution_ids_count"] == 0


def test_duplicate_execution_skips_second_rest_when_current(recon_env):
    ledger = _ledger()
    session = {"symbol": "DOGEUSDT", "live_setup_id": "x-live", "trade_generation": 1}
    ex = _mock_executor(long_qty="10000", short_qty="5000")
    reconcile_after_worker_fills(
        symbol="DOGEUSDT",
        live_setup_id="x-live",
        session_doc=session,
        ledger=ledger,
        applied_execution_ids=["e1"],
        executor=ex,
    )
    out2 = reconcile_after_worker_fills(
        symbol="DOGEUSDT",
        live_setup_id="x-live",
        session_doc=session,
        ledger=ledger,
        applied_execution_ids=[],
        executor=ex,
    )
    assert out2.get("reason") == "snapshot_current"
    assert ex.reconcile_positions.call_count == 1


def test_stale_rest_blocks_dependent_writes(recon_env):
    ledger = _ledger(short="2500")
    session = {"symbol": "DOGEUSDT", "live_setup_id": "x-live", "trade_generation": 1}
    ex = _mock_executor(long_qty="10000", short_qty="5000")
    out = reconcile_after_worker_fills(
        symbol="DOGEUSDT",
        live_setup_id="x-live",
        session_doc=session,
        ledger=ledger,
        applied_execution_ids=["e-stale"],
        executor=ex,
        max_attempts=1,
    )
    assert out.get("blocked") is True
    assert dependent_position_writes_blocked(session)
    assert session["confirmed_position_snapshot"]["status"] in (STATUS_MISMATCH, STATUS_PENDING)


def test_fresh_rest_resolves_after_retry(recon_env):
    ledger = _ledger(short="2500")
    session = {"symbol": "DOGEUSDT", "live_setup_id": "x-live", "trade_generation": 1}
    calls = {"n": 0}

    def _lagging(symbol: str) -> dict:
        calls["n"] += 1
        short = "5000" if calls["n"] == 1 else "2500"
        return _mock_executor(long_qty="10000", short_qty=short).reconcile_positions(symbol)

    ex = MagicMock()
    ex.reconcile_positions.side_effect = _lagging
    out = reconcile_after_worker_fills(
        symbol="DOGEUSDT",
        live_setup_id="x-live",
        session_doc=session,
        ledger=ledger,
        applied_execution_ids=["e1"],
        executor=ex,
        max_attempts=3,
    )
    assert out.get("confirmed") is True
    assert calls["n"] == 2
    assert not dependent_position_writes_blocked(session)


def test_accounting_for_orders_uses_confirmed_sizes(recon_env):
    ledger = _ledger()
    session = {
        "confirmed_position_snapshot": {
            "status": STATUS_CONFIRMED,
            "long_qty": "10000",
            "short_qty": "2500",
            "long_avg": "0.06",
            "short_avg": "0.058",
        }
    }
    merged = accounting_for_order_functions(session, ledger)
    assert merged is not None
    assert merged.short_qty == Decimal("2500")
    assert merged.realized_gross_pnl == ledger.realized_gross_pnl
    assert merged.fees_paid == ledger.fees_paid


def test_be_formula_unchanged_with_merged_accounting(recon_env):
    ledger = _ledger(short="5000")
    merged = accounting_for_order_functions(
        {
            "confirmed_position_snapshot": {
                "status": STATUS_CONFIRMED,
                "long_qty": "10000",
                "short_qty": "5000",
                "long_avg": "0.06",
                "short_avg": "0.058",
            }
        },
        ledger,
    )
    assert merged is not None
    be = compute_combined_be(merged, None, calculated_at="test")
    direct, _ = combined_be_price(
        q_l=merged.long_qty,
        q_s=merged.short_qty,
        p_l=merged.long_avg,
        p_s=merged.short_avg,
        r_gross=merged.realized_gross_pnl,
        f_paid=merged.fees_paid,
        funding_net=merged.funding_net,
    )
    assert be.price == direct


def test_p1hfg_blocks_open_when_reconcile_pending(recon_env, monkeypatch):
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_SCOPE", "initial_p1hfg")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    session = {
        "symbol": "DOGEUSDT",
        "live_setup_id": "hlm-test-live",
        "trade_generation": 1,
        "opening_writes_blocked": True,
        "confirmed_position_snapshot": {"status": STATUS_PENDING, "pending_execution_ids": ["x"]},
    }
    ledger = _ledger()
    preview = {
        "action_lines": [
            {"hedge_action": "hedge_open_50", "live_line_ref": "ll-h1", "trigger_price_exchange": "0.05", "trigger_direction": "down"},
            {"hedge_action": "hedge_close_25", "live_line_ref": "ll-tp1", "trigger_price_exchange": "0.04", "trigger_direction": "down"},
        ],
        "strategy": {"planned_long_qty": "10000"},
    }
    session["order_map"] = {"ll-h1": {"hedge_action": "hedge_open_50"}}
    out = process_p1hfg_tick(
        symbol="DOGEUSDT",
        live_setup_id="hlm-test-live",
        setup_id="hlm-test",
        preview=preview,
        session_doc=session,
        accounting=ledger,
        executor=None,
        open_orders=[],
        open_orders_snapshot_ok=True,
        submit_hedge_fn=MagicMock(),
    )
    lc = out.get("lifecycle") or {}
    assert "POSITION_RECONCILE_PENDING" in (lc.get("blockers") or [])
    assert dependent_position_writes_blocked(session)