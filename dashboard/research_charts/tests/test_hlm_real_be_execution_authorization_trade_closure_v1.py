"""BE execution authorization (coordinator) + full-trade closure — mocked exchange."""

from __future__ import annotations

import time
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from research_charts.hlm_central_post_fill_reconcile_v1 import STATUS_CONFIRMED
from research_charts.hlm_hedge_execution_scope_v1 import hedge_worker_legacy_dependent_writes_allowed
from research_charts.hlm_hedge_lifecycle_v1 import HEDGE_FILLED, merge_lifecycle, persist_lifecycle
from research_charts.hlm_live_full_trade_closure_v1 import process_full_trade_be_closure_tick
from research_charts.hlm_live_real_dynamic_be_authorization_v1 import dynamic_be_exit_worker_writes_authorized
from research_charts.hlm_live_real_exit_lifecycle_v1 import plan_real_dynamic_exit_sync
from research_charts.hlm_live_real_exit_sync_v1 import sync_dynamic_exits_to_real_exchange
from research_charts.hlm_position_authority_v1 import CONFIRMED_ACTIVE, CONFIRMED_FLAT
from research_charts.hlm_setup_ledger_v1 import HlmAccountingState, replay_ledger
from research_charts.hlm_simulation_accounting_v1 import fixture_doge_ref_a
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from research_charts.hlm_trade_coordinator_v1 import ACTION_DYNAMIC_BE_EXIT_SYNC, evaluate_trade_coordinator


@pytest.fixture
def auth_env(tmp_path, monkeypatch):
    apply_hlm_test_isolation(monkeypatch, tmp_path)
    monkeypatch.setenv("HLM_AUDIT_READ_ONLY", "1")
    monkeypatch.setenv("HLM_FORBID_LIVE_EXCHANGE_WRITES", "1")
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_SCOPE", "initial_p1hfg")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setenv("HLM_TRADE_COORDINATOR_ENFORCEMENT", "0")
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


def _coord_session() -> dict:
    return {
        "symbol": "DOGEUSDT",
        "live_setup_id": "hlm-test-live",
        "trade_generation": 1,
        "real_session_active": True,
        "dynamic_exits_armed": True,
        "position_authority": {
            "source": "rest_position_snapshot",
            "data_validity": "valid",
            "freshness": "fresh",
            "long_state": CONFIRMED_ACTIVE,
            "short_state": CONFIRMED_ACTIVE,
            "observed_rest_long_qty": "10000",
            "observed_rest_short_qty": "5000",
            "snapshot_timestamp": time.time(),
        },
        "hedge_lifecycle_p1hfg": {
            "schema": "p1hfg_v1",
            "hedge_state": HEDGE_FILLED,
            "hedge_cum_filled_qty": "5000",
            "first_tp_done": True,
        },
    }


def _confirmed_snap(ledger: HlmAccountingState) -> dict:
    return {
        "status": STATUS_CONFIRMED,
        "schema": "hlm_confirmed_position_snapshot_v1",
        "ledger_revision": ledger.ledger_revision,
        "long_qty": format(ledger.long_qty, "f"),
        "short_qty": format(ledger.short_qty, "f"),
        "long_avg": "0.06",
        "short_avg": "0.058",
        "position_revision": "posrev-auth-01",
    }


def test_legacy_dependent_writes_still_off_under_p1hfg(auth_env):
    assert hedge_worker_legacy_dependent_writes_allowed() is False


def test_coordinator_allows_dynamic_be_without_legacy_blanket(auth_env):
    ledger = _ledger()
    session = {**_coord_session(), "confirmed_position_snapshot": _confirmed_snap(ledger)}
    coord = evaluate_trade_coordinator(
        session_doc=session,
        symbol="DOGEUSDT",
        live_setup_id="hlm-test-live",
        accounting_long=ledger.long_qty,
        accounting_short=ledger.short_qty,
        open_orders=[],
        open_orders_snapshot_ok=True,
    )
    allowed = {row.get("action") for row in coord.get("allowed_actions") or []}
    assert ACTION_DYNAMIC_BE_EXIT_SYNC in allowed
    auth = dynamic_be_exit_worker_writes_authorized(
        session_doc=session,
        symbol="DOGEUSDT",
        live_setup_id="hlm-test-live",
        accounting=ledger,
        open_orders=[],
        open_orders_snapshot_ok=True,
        preview={"strategy": {}},
    )
    assert auth.get("authorized") is True


def test_dynamic_be_auth_denied_without_confirmed_snapshot(auth_env):
    ledger = _ledger()
    session = _coord_session()
    auth = dynamic_be_exit_worker_writes_authorized(
        session_doc=session,
        symbol="DOGEUSDT",
        live_setup_id="hlm-test-live",
        accounting=ledger,
        open_orders=[],
        open_orders_snapshot_ok=True,
        preview=None,
    )
    assert auth.get("authorized") is False
    assert auth.get("reason") == "missing_confirmed_position_snapshot"


def test_dynamic_be_sync_submits_under_coordinator_auth(auth_env):
    ledger = _ledger()
    session = {**_coord_session(), "confirmed_position_snapshot": _confirmed_snap(ledger)}
    ex = MagicMock()
    ex.submit_trading_stop_prep.return_value = {"ok": True, "actual_exchange_writes": 1}
    prep = plan_real_dynamic_exit_sync(
        symbol="DOGEUSDT",
        setup_id="hlm-test",
        session_doc=session,
        preview={"strategy": {}},
        ledger=ledger,
        position_snapshot=None,
        existing_legs={},
    )
    with patch("research_charts.hlm_live_real_exit_sync_v1.real_execution_armed", return_value=True):
        out = sync_dynamic_exits_to_real_exchange(
            symbol="DOGEUSDT",
            setup_id="hlm-test",
            accounting=ledger,
            position_snapshot=None,
            existing_legs={},
            live_setup_id="hlm-test-live",
            executor=ex,
            exit_levels=prep.get("exit_levels"),
            sync_plan=prep.get("sync_plan"),
            composite_exit_revision=prep.get("composite_exit_revision"),
            session_doc=session,
            open_orders=[],
            open_orders_snapshot_ok=True,
        )
    assert out.get("ok")
    assert ex.submit_trading_stop_prep.call_count >= 1


def test_manual_override_skip_still_blocks_exchange_writes(auth_env):
    ledger = _ledger()
    session = {
        **_coord_session(),
        "confirmed_position_snapshot": _confirmed_snap(ledger),
        "manual_exit_overrides": {"long_tp": "0.081"},
    }
    prep = plan_real_dynamic_exit_sync(
        symbol="DOGEUSDT",
        setup_id="hlm-test",
        session_doc=session,
        preview={},
        ledger=ledger,
        position_snapshot=None,
        existing_legs={},
    )
    short_px = prep["sync_plan"].get("short_sl_price")
    legs = {
        "long_tp": {"confirmed_price": "0.081"},
        "short_sl": {"confirmed_price": short_px},
    }
    from research_charts.hlm_live_real_exit_lifecycle_v1 import record_applied_exit_revision

    prep_apply = plan_real_dynamic_exit_sync(
        symbol="DOGEUSDT",
        setup_id="hlm-test",
        session_doc=session,
        preview={},
        ledger=ledger,
        position_snapshot=None,
        existing_legs=legs,
    )
    record_applied_exit_revision(session, prep_apply["composite_exit_revision"])
    prep = plan_real_dynamic_exit_sync(
        symbol="DOGEUSDT",
        setup_id="hlm-test",
        session_doc=session,
        preview={},
        ledger=ledger,
        position_snapshot=None,
        existing_legs=legs,
    )
    assert prep.get("skip_automatic_sync")


def test_long_tp_first_does_not_mark_setup_completed(auth_env):
    ledger = _ledger(long="0", short="5000")
    out = process_full_trade_be_closure_tick(
        symbol="DOGEUSDT",
        live_setup_id="hlm-test-live",
        setup_id="hlm-test",
        session_doc={
            **_coord_session(),
            "confirmed_position_snapshot": _confirmed_snap(ledger),
        },
        ledger=ledger,
        executor=MagicMock(submit_dl007_remainder_close=MagicMock(return_value={"ok": True, "actual_exchange_writes": 0})),
        preview={},
        open_orders=[],
        open_orders_snapshot_ok=True,
        applied_execution_ids=["e-long-tp"],
    )
    assert out.get("closure_scenario") == "long_exit_short_remainder"
    assert out.get("setup_completed") is False


def test_short_sl_first_preserves_long_tp_binding(auth_env):
    ledger = _ledger(long="10000", short="0")
    sess = {**_coord_session(), "confirmed_position_snapshot": _confirmed_snap(ledger), "exit_legs": {"short_sl": {"confirmed_price": "0.05"}, "long_tp": {"confirmed_price": "0.07"}}}
    out = process_full_trade_be_closure_tick(
        symbol="DOGEUSDT",
        live_setup_id="hlm-test-live",
        setup_id="hlm-test",
        session_doc=sess,
        ledger=ledger,
        executor=None,
        preview={},
        open_orders=[],
        open_orders_snapshot_ok=True,
    )
    assert out.get("closure_scenario") == "short_exit_long_remainder"
    assert "short_sl" not in (sess.get("exit_legs") or {})
    assert sess["exit_legs"].get("long_tp")


def test_both_flat_clears_exit_bindings(auth_env):
    ledger = _ledger(long="0", short="0")
    sess = {
        **_coord_session(),
        "confirmed_position_snapshot": _confirmed_snap(ledger),
        "exit_legs": {"long_tp": {"confirmed_price": "0.06"}},
        "manual_exit_overrides": {"long_tp": "0.06"},
    }
    out = process_full_trade_be_closure_tick(
        symbol="DOGEUSDT",
        live_setup_id="hlm-test-live",
        setup_id="hlm-test",
        session_doc=sess,
        ledger=ledger,
        executor=None,
        preview={},
        open_orders=[],
        open_orders_snapshot_ok=True,
    )
    assert out.get("closure_scenario") == "both_flat"
    assert out.get("exit_bindings_cleared")
    assert not sess.get("exit_legs")


def test_enforcement_on_requires_coordinator_allow(auth_env, monkeypatch):
    monkeypatch.setenv("HLM_TRADE_COORDINATOR_ENFORCEMENT", "1")
    ledger = _ledger(short="0")
    session = {
        **_coord_session(),
        "confirmed_position_snapshot": _confirmed_snap(ledger),
        "dynamic_exits_armed": False,
        "hedge_lifecycle_p1hfg": {"hedge_state": "HEDGE_PREPARED"},
    }
    auth = dynamic_be_exit_worker_writes_authorized(
        session_doc=session,
        symbol="DOGEUSDT",
        live_setup_id="hlm-test-live",
        accounting=ledger,
        open_orders=[],
        open_orders_snapshot_ok=True,
        preview=None,
    )
    assert auth.get("authorized") is False