"""Reproduce tg8 BE sync path (personal REAL test trade_generation 8)."""

from __future__ import annotations

from decimal import Decimal
from unittest.mock import MagicMock, patch

import pytest

from research_charts.hlm_live_real_exit_lifecycle_v1 import plan_real_dynamic_exit_sync
from research_charts.hlm_live_real_exit_sync_v1 import sync_dynamic_exits_to_real_exchange
from research_charts.hlm_setup_ledger_v1 import HlmAccountingState
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation


@pytest.fixture
def tg8_env(tmp_path, monkeypatch):
    apply_hlm_test_isolation(monkeypatch, tmp_path)
    monkeypatch.setenv("HLM_AUDIT_READ_ONLY", "1")
    monkeypatch.setenv("HLM_FORBID_LIVE_EXCHANGE_WRITES", "0")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setenv("HLM_TRADE_COORDINATOR_ENFORCEMENT", "1")
    monkeypatch.delenv("HLM_MOCK_EXECUTION", raising=False)
    yield


def _tg8_ledger() -> HlmAccountingState:
    return HlmAccountingState(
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


def _tg8_session() -> dict:
    from research_charts.hlm_hedge_lifecycle_v1 import HEDGE_FILLED, TP_ACTIVE
    from research_charts.hlm_position_authority_v1 import CONFIRMED_ACTIVE

    return {
        "symbol": "DOGEUSDT",
        "live_setup_id": "hlm-dogeusdt-baee881d-live",
        "trade_generation": 8,
        "state_revision": 934,
        "real_session_active": True,
        "dynamic_exits_armed": True,
        "entry_submit_status": "ORDER_CONFIRMED",
        "hlm_main_state": "S6_PARTIAL_TP_PENDING",
        "accounting": {"long_qty": "500", "short_qty": "250"},
        "position_authority": {
            "source": "rest_position_snapshot",
            "data_validity": "valid",
            "freshness": "fresh",
            "long_state": CONFIRMED_ACTIVE,
            "short_state": CONFIRMED_ACTIVE,
            "observed_rest_long_qty": "500",
            "observed_rest_short_qty": "250",
            "snapshot_timestamp": 9_999_999_999.0,
            "symbol": "DOGEUSDT",
            "live_setup_id": "hlm-dogeusdt-baee881d-live",
            "trade_generation": 8,
        },
        "hedge_lifecycle_p1hfg": {
            "schema": "p1hfg_v1",
            "hedge_state": HEDGE_FILLED,
            "hedge_cum_filled_qty": "250",
            "tp_state": TP_ACTIVE,
            "tp_ack": True,
            "first_tp_done": True,
            "tp_order_id": "9dbe8191-0000-0000-0000-000000000001",
            "rehedge_state": "REHEDGE_ACTIVE",
        },
        "order_map": {
            "hedge-25": {
                "order_id": "9dbe8191-0000-0000-0000-000000000001",
                "hedge_action": "hedge_close_25",
            }
        },
        "confirmed_position_snapshot": {
            "schema": "hlm_confirmed_position_snapshot_v1",
            "status": "confirmed",
            "long_qty": "500",
            "short_qty": "250",
            "long_avg": "0.0485",
            "short_avg": "0.04848",
            "ledger_revision": "b4caefce6fddddea",
            "position_revision": "4f6834bec2f4bb40b461",
        },
        "exit_legs": {"short_sl": {"confirmed_price": "0.04801"}, "long_tp": {}},
    }


def test_tg8_be_sync_reaches_trading_stop_submits(tg8_env):
    from research_charts.hlm_live_real_store_v1 import save_real_session

    session = _tg8_session()
    ledger = _tg8_ledger()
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
    assert prep.get("ok")
    assert prep.get("skip_automatic_sync") is False
    be_px = (prep.get("combined_be") or {}).get("price")
    assert be_px == "0.04868034"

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
    pi = session.get("pending_intent") or {}
    assert pi.get("action") == "DYNAMIC_BE_EXIT_SYNC"
    assert pi.get("status") in ("acked", "completed", "discarded")
