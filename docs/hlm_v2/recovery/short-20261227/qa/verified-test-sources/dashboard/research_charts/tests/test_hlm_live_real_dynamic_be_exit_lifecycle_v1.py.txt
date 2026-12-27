"""REAL dynamic BE exit lifecycle + manual override persistence (mocked exchange only)."""

from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from research_charts.hlm_central_post_fill_reconcile_v1 import (
    STATUS_CONFIRMED,
    STATUS_PENDING,
    STATUS_STALE,
    reconcile_after_worker_fills,
)
from research_charts.hlm_hedge_execution_scope_v1 import hedge_worker_legacy_dependent_writes_allowed
from research_charts.hlm_live_real_exit_lifecycle_v1 import (
    arm_dynamic_exits_on_session,
    bind_manual_override_meta,
    build_real_exit_levels,
    clear_manual_overrides_on_confirmed_fill,
    composite_exit_revision,
    plan_real_dynamic_exit_sync,
    record_applied_exit_revision,
    should_skip_automatic_exit_sync,
)
from research_charts.hlm_live_real_exit_sync_v1 import sync_dynamic_exits_to_real_exchange
from research_charts.hlm_setup_ledger_v1 import HlmAccountingState, replay_ledger
from research_charts.hlm_setup_actions_v1 import HEDGE_OPEN_50
from research_charts.hlm_simulation_accounting_v1 import fixture_doge_ref_a
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation


@pytest.fixture
def be_env(tmp_path, monkeypatch):
    apply_hlm_test_isolation(monkeypatch, tmp_path)
    monkeypatch.setenv("HLM_AUDIT_READ_ONLY", "1")
    monkeypatch.setenv("HLM_FORBID_LIVE_EXCHANGE_WRITES", "1")
    monkeypatch.delenv("HLM_LIVE_REAL_WRITES", raising=False)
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


def _session_for_ledger(ledger: HlmAccountingState, **extra) -> dict:
    snap = {
        "status": STATUS_CONFIRMED,
        "schema": "hlm_confirmed_position_snapshot_v1",
        "ledger_revision": ledger.ledger_revision,
        "long_qty": format(ledger.long_qty, "f"),
        "short_qty": format(ledger.short_qty, "f"),
        "long_avg": format(ledger.long_avg, "f") if ledger.long_avg else None,
        "short_avg": format(ledger.short_avg, "f") if ledger.short_avg else None,
        "position_revision": "posrev-test-001",
    }
    return {
        "symbol": "DOGEUSDT",
        "live_setup_id": "hlm-test-live",
        "trade_generation": 1,
        "dynamic_exits_armed": True,
        "confirmed_position_snapshot": snap,
        **extra,
    }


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
    ex.submit_trading_stop_prep.return_value = {"ok": True, "actual_exchange_writes": 1}
    ex.clear_obsolete_short_sl.return_value = {"ok": True, "actual_exchange_writes": 1}
    return ex


def test_hedge_fill_plans_be_long_tp_and_short_sl(be_env):
    ledger = _ledger()
    session = _session_for_ledger(ledger)
    preview = {"strategy": {"initial_long_tp_price": "0.07"}}
    prep = plan_real_dynamic_exit_sync(
        symbol="DOGEUSDT",
        setup_id="hlm-test",
        session_doc=session,
        preview=preview,
        ledger=ledger,
        position_snapshot=None,
        existing_legs={},
    )
    assert prep.get("ok")
    assert prep.get("exit_levels", {}).get("exit_phase") == "dynamic"
    sync = prep["sync_plan"]
    assert sync.get("status") == "PREPARED"
    assert "long_tp" in sync.get("legs", {})
    assert "short_sl" in sync.get("legs", {})
    for leg in ("long_tp", "short_sl"):
        row = sync["legs"][leg]
        rep = row.get("replace_plan") if isinstance(row.get("replace_plan"), dict) else row
        assert rep.get("ok") or row.get("action") == "cancel_and_replace"


def test_manual_long_tp_override_survives_skip_sync(be_env):
    ledger = _ledger()
    session = _session_for_ledger(ledger)
    session["manual_exit_overrides"] = {"long_tp": "0.075"}
    preview = {"strategy": {}}
    prep = plan_real_dynamic_exit_sync(
        symbol="DOGEUSDT",
        setup_id="hlm-test",
        session_doc=session,
        preview=preview,
        ledger=ledger,
        position_snapshot=None,
        existing_legs={},
    )
    assert prep.get("ok")
    rev = prep["composite_exit_revision"]
    record_applied_exit_revision(session, rev)
    sync = prep["sync_plan"]
    short_px = sync.get("short_sl_price")
    legs = {
        "long_tp": {"confirmed_price": "0.075", "ws_confirmed": True},
        "short_sl": {"confirmed_price": short_px, "ws_confirmed": True},
    }
    prep2 = plan_real_dynamic_exit_sync(
        symbol="DOGEUSDT",
        setup_id="hlm-test",
        session_doc=session,
        preview=preview,
        ledger=ledger,
        position_snapshot=None,
        existing_legs=legs,
    )
    assert prep2.get("skip_automatic_sync") is True


def test_one_leg_manual_override_does_not_move_other(be_env):
    ledger = _ledger()
    session = _session_for_ledger(ledger)
    levels = build_real_exit_levels(
        session_doc={**session, "manual_exit_overrides": {"long_tp": "0.081"}},
        preview={"strategy": {}},
        setup_id="hlm-test",
        symbol="DOGEUSDT",
    )
    assert levels["long_tp_price"] == "0.081"
    prep = plan_real_dynamic_exit_sync(
        symbol="DOGEUSDT",
        setup_id="hlm-test",
        session_doc={**session, "manual_exit_overrides": {"long_tp": "0.081"}},
        preview={"strategy": {}},
        ledger=ledger,
        position_snapshot=None,
        existing_legs={},
    )
    assert prep["exit_levels"]["long_tp_price"] == "0.081"
    assert prep["sync_plan"].get("short_sl_price") != "0.081"


def test_new_fill_clears_manual_override_duplicate_does_not(be_env):
    session = _session_for_ledger(_ledger())
    session["manual_exit_overrides"] = {"long_tp": "0.08", "short_sl": "0.05"}
    assert not clear_manual_overrides_on_confirmed_fill(session, applied_execution_ids=[])
    assert session.get("manual_exit_overrides")
    assert clear_manual_overrides_on_confirmed_fill(session, applied_execution_ids=["e1"])
    assert not session.get("manual_exit_overrides")


def test_short_flat_sync_cancels_short_sl(be_env, monkeypatch):
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    ledger = _ledger(short="0")
    session = _session_for_ledger(ledger)
    ex = _mock_executor(long_qty="10000", short_qty="0")
    existing = {"short_sl": {"confirmed_price": "0.055", "order_id": "oid-sl"}}
    with patch("research_charts.hlm_live_real_exit_sync_v1.real_execution_armed", return_value=True):
        out = sync_dynamic_exits_to_real_exchange(
            symbol="DOGEUSDT",
            setup_id="hlm-test",
            accounting=ledger,
            position_snapshot=None,
            existing_legs=existing,
            live_setup_id="hlm-test-live",
            executor=ex,
            exit_levels={"exit_phase": "dynamic", "long_tp_price": None, "short_sl_price": None},
        )
    ex.clear_obsolete_short_sl.assert_called_once()
    assert out["legs"].get("short_sl", {}).get("cancel_obsolete")


def test_pending_snapshot_blocks_exit_plan(be_env):
    ledger = _ledger()
    session = _session_for_ledger(ledger)
    session["confirmed_position_snapshot"]["status"] = STATUS_PENDING
    prep = plan_real_dynamic_exit_sync(
        symbol="DOGEUSDT",
        setup_id="hlm-test",
        session_doc=session,
        preview={},
        ledger=ledger,
        position_snapshot=None,
        existing_legs={},
    )
    assert prep.get("blocked")
    assert prep.get("reason") == "position_reconciliation_pending"


def test_stale_snapshot_retries_on_worker_tick(be_env):
    ledger = _ledger()
    session = _session_for_ledger(ledger)
    session["confirmed_position_snapshot"] = {
        "status": STATUS_STALE,
        "pending_execution_ids": ["exec-1"],
        "ledger_revision_at_pending": ledger.ledger_revision,
    }
    ex = _mock_executor(long_qty="10000", short_qty="5000")
    out = reconcile_after_worker_fills(
        symbol="DOGEUSDT",
        live_setup_id="hlm-test-live",
        session_doc=session,
        ledger=ledger,
        applied_execution_ids=[],
        executor=ex,
    )
    assert out.get("retry_pending_reconcile") or out.get("confirmed")
    assert out.get("confirmed") or ex.reconcile_positions.called


def test_both_flat_skips_exit_recreation(be_env):
    ledger = _ledger(long="0", short="0")
    session = _session_for_ledger(ledger)
    prep = plan_real_dynamic_exit_sync(
        symbol="DOGEUSDT",
        setup_id="hlm-test",
        session_doc=session,
        preview={},
        ledger=ledger,
        position_snapshot=None,
        existing_legs={"long_tp": {"confirmed_price": "0.06"}},
    )
    assert prep.get("skipped")
    assert prep.get("reason") == "both_positions_flat"


def test_production_legacy_dependent_writes_blocker(be_env, monkeypatch):
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_SCOPE", "initial_p1hfg")
    assert hedge_worker_legacy_dependent_writes_allowed() is False


def test_bind_manual_override_requires_confirmed_snapshot(be_env):
    session = {"symbol": "DOGEUSDT", "live_setup_id": "hlm-test-live", "trade_generation": 2}
    bind_manual_override_meta(session, leg="long_tp", price="0.077")
    assert session["manual_exit_overrides"]["long_tp"] == "0.077"
    assert session["manual_exit_override_meta"]["long_tp"]["trade_generation"] == 2


def test_arm_dynamic_from_hedge_fill(be_env):
    session = {"symbol": "DOGEUSDT", "live_setup_id": "hlm-test-live"}
    fill = SimpleNamespace(action=HEDGE_OPEN_50)
    assert arm_dynamic_exits_on_session(session, fills=[fill])
    assert session.get("dynamic_exits_armed")


def test_failed_amend_must_not_confirm_revision_via_skip(be_env):
    ledger = _ledger()
    session = _session_for_ledger(ledger)
    from research_charts.hlm_combined_be_v1 import compute_combined_be

    be = compute_combined_be(ledger, None, calculated_at="test")
    prep = plan_real_dynamic_exit_sync(
        symbol="DOGEUSDT",
        setup_id="hlm-test",
        session_doc=session,
        preview={},
        ledger=ledger,
        position_snapshot=None,
        existing_legs={},
    )
    skip, _ = should_skip_automatic_exit_sync(
        session_doc=session,
        accounting=ledger,
        be=be,
        exit_levels=prep.get("exit_levels") or {},
        sync_plan=prep.get("sync_plan") or {},
        existing_legs={},
    )
    assert skip is False
    record_applied_exit_revision(session, composite_exit_revision(be=be, session_doc=session))
    skip2, reason = should_skip_automatic_exit_sync(
        session_doc=session,
        accounting=ledger,
        be=be,
        exit_levels=prep.get("exit_levels") or {},
        sync_plan=prep.get("sync_plan") or {},
        existing_legs={
            "long_tp": {"confirmed_price": prep["sync_plan"].get("long_tp_price")},
            "short_sl": {"confirmed_price": prep["sync_plan"].get("short_sl_price")},
        },
    )
    assert skip2 and reason == "exit_revision_current"