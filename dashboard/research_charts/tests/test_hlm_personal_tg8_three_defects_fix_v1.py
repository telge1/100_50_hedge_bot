"""Personal REAL tg8 regression — entry overlay, BE intent recovery, BE path."""

from __future__ import annotations

from decimal import Decimal
from unittest.mock import MagicMock, patch

import pytest

from research_charts.hlm_live_entry_fill_authority_v1 import (
    authoritative_long_entry_fill_price,
    clear_obsolete_real_entry_fill_fields,
)
from research_charts.hlm_live_entry_overlay_v1 import build_real_market_entry_fill_overlay
from research_charts.hlm_live_real_dynamic_be_authorization_v1 import (
    recover_dynamic_be_exit_coordinator_intent_on_fault,
)
from research_charts.hlm_live_real_exit_lifecycle_v1 import plan_real_dynamic_exit_sync
from research_charts.hlm_live_real_exit_sync_v1 import sync_dynamic_exits_to_real_exchange
from research_charts.hlm_live_real_store_v1 import save_real_session
from research_charts.hlm_setup_ledger_v1 import HlmAccountingState
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from research_charts.hlm_trade_coordinator_v1 import ACTION_DYNAMIC_BE_EXIT_SYNC, normalize_pending_intent


@pytest.fixture
def fix_env(tmp_path, monkeypatch):
    apply_hlm_test_isolation(monkeypatch, tmp_path)
    monkeypatch.setenv("HLM_AUDIT_READ_ONLY", "1")
    monkeypatch.setenv("HLM_FORBID_LIVE_EXCHANGE_WRITES", "0")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setenv("HLM_TRADE_COORDINATOR_ENFORCEMENT", "1")
    monkeypatch.delenv("HLM_MOCK_EXECUTION", raising=False)
    yield


def _tg8_session_stale_entry() -> dict:
    return {
        "symbol": "DOGEUSDT",
        "live_setup_id": "hlm-dogeusdt-baee881d-live",
        "trade_generation": 8,
        "real_session_active": True,
        "entry_fill_price_exchange": "0.048",
        "confirmed_entry_fill_price": "0.048",
        "confirmed_position_snapshot": {
            "schema": "hlm_confirmed_position_snapshot_v1",
            "status": "confirmed",
            "trade_generation": 8,
            "long_qty": "500",
            "short_qty": "250",
            "long_avg": "0.0485",
            "short_avg": "0.04848",
            "ledger_revision": "b4caefce6fddddea",
            "position_revision": "4f6834bec2f4bb40b461",
        },
        "order_map": {
            "live-entry": {
                "confirmed_limit_price": "0.0485",
                "trade_generation": 8,
            }
        },
    }


def test_long_entry_overlay_prefers_confirmed_snapshot_over_stale_top_level():
    session = _tg8_session_stale_entry()
    assert authoritative_long_entry_fill_price(session) == "0.0485"
    row = build_real_market_entry_fill_overlay(
        symbol="DOGEUSDT",
        setup_id="hlm-dogeusdt-baee881d-live",
        session=session,
        preview={"strategy": {"entry_type": "Market", "planned_long_qty": "500"}},
    )
    assert row is not None
    assert row["price"] == 0.0485
    assert row["axis_price_label"] == "0.0485"


def test_clear_obsolete_entry_fill_on_flat_bump_pattern():
    session = _tg8_session_stale_entry()
    session["trade_generation"] = 9
    assert clear_obsolete_real_entry_fill_fields(session) is True
    assert "entry_fill_price_exchange" not in session


def test_be_intent_recovered_after_sync_fault(fix_env):
    session = _tg8_session_stale_entry()
    session.update(
        {
            "dynamic_exits_armed": True,
            "entry_submit_status": "ORDER_CONFIRMED",
            "pending_intent": {
                "schema": "p3_pending_intent_v1",
                "action": ACTION_DYNAMIC_BE_EXIT_SYNC,
                "action_id": "tc-DYNAMIC_BE_EXIT_SYNC-testid",
                "status": "pending",
            },
        }
    )
    save_real_session(session)
    recover_dynamic_be_exit_coordinator_intent_on_fault(
        session_doc=session,
        symbol="DOGEUSDT",
        live_setup_id="hlm-dogeusdt-baee881d-live",
        action_id="tc-DYNAMIC_BE_EXIT_SYNC-testid",
        error_type="TypeError",
        message="simulated",
    )
    pi = normalize_pending_intent(session.get("pending_intent"))
    assert pi is not None
    assert pi.get("status") == "discarded"
    assert pi.get("outcome") == "rejected_or_skipped"


def test_be_sync_finalizes_intent_and_calls_trading_stops(fix_env):
    from research_charts.hlm_hedge_lifecycle_v1 import HEDGE_FILLED, TP_ACTIVE
    from research_charts.hlm_position_authority_v1 import CONFIRMED_ACTIVE

    ledger = HlmAccountingState(
        hedge_setup_id="hlm-dogeusdt",
        symbol="DOGEUSDT",
        original_main_position_qty=Decimal("500"),
        long_qty=Decimal("500"),
        long_avg=Decimal("0.0485"),
        short_qty=Decimal("250"),
        short_avg=Decimal("0.04848"),
        realized_gross_pnl=Decimal("0"),
        fees_paid=Decimal("0.02000351"),
        funding_net=Decimal("0"),
        fill_count=5,
        ledger_revision="b4caefce6fddddea",
        data_source="WORKER",
        accounting_status="ok",
    )
    session = _tg8_session_stale_entry()
    session.update(
        {
            "dynamic_exits_armed": True,
            "entry_submit_status": "ORDER_CONFIRMED",
            "accounting": {"long_qty": "500", "short_qty": "250"},
            "position_authority": {
                "source": "rest_position_snapshot",
                "data_validity": "valid",
                "freshness": "fresh",
                "long_state": CONFIRMED_ACTIVE,
                "short_state": CONFIRMED_ACTIVE,
                "trade_generation": 8,
            },
            "hedge_lifecycle_p1hfg": {
                "schema": "p1hfg_v1",
                "hedge_state": HEDGE_FILLED,
                "hedge_cum_filled_qty": "250",
                "tp_state": TP_ACTIVE,
                "first_tp_done": True,
            },
            "exit_legs": {"short_sl": {"confirmed_price": "0.04801"}, "long_tp": {}},
        }
    )
    save_real_session(session)
    preview = {"strategy": {"initial_long_tp_price": "0.04801", "entry_type": "Market"}}
    prep = plan_real_dynamic_exit_sync(
        symbol="DOGEUSDT",
        setup_id="hlm-dogeusdt",
        session_doc=session,
        preview=preview,
        ledger=ledger,
        position_snapshot=None,
        existing_legs=session["exit_legs"],
    )
    assert (prep.get("combined_be") or {}).get("price") == "0.04868034"
    ex = MagicMock()
    ex.submit_trading_stop_prep.return_value = {"ok": True, "actual_exchange_writes": 1, "confirm": {}}
    ex.clear_obsolete_short_sl.return_value = {"ok": True, "actual_exchange_writes": 0}
    with patch("research_charts.hlm_live_real_exit_sync_v1.real_execution_armed", return_value=True), patch(
        "research_charts.hlm_live_real_dynamic_be_authorization_v1.hedge_execution_writes_allowed",
        return_value=True,
    ):
        out = sync_dynamic_exits_to_real_exchange(
            symbol="DOGEUSDT",
            setup_id="hlm-dogeusdt",
            accounting=prep["accounting"],
            position_snapshot=None,
            existing_legs=session["exit_legs"],
            live_setup_id="hlm-dogeusdt-baee881d-live",
            executor=ex,
            exit_levels=prep.get("exit_levels"),
            sync_plan=prep.get("sync_plan"),
            composite_exit_revision=prep.get("composite_exit_revision"),
            session_doc=session,
            open_orders=[],
            open_orders_snapshot_ok=True,
            preview=preview,
        )
    assert out.get("ok")
    assert ex.submit_trading_stop_prep.call_count >= 1
    pi = normalize_pending_intent(session.get("pending_intent"))
    assert pi is not None
    assert pi.get("status") in ("acked", "completed", "discarded")