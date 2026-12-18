"""P2 — Automatic strategy paths without public ticker (event-driven integration)."""

from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from research_charts.hlm_exit_sync_v1 import plan_dynamic_be_exit_sync
from research_charts.hlm_live_conditional_prepare_v1 import prepare_line_order
from research_charts.hlm_live_exchange_snapshot_v1 import LiveExchangeSnapshot
from research_charts.hlm_live_rehedge_execution_v1 import process_automatic_rehedge_v1
from research_charts.hlm_hedge_lifecycle_v1 import REHEDGE_REJECTED, TP_ACTIVE, merge_lifecycle
from research_charts.hlm_position_model_v1 import DATA_SOURCE_EXCHANGE, HlmPositionSnapshot
from research_charts.hlm_setup_ledger_v1 import HlmAccountingState
from research_charts.tests.hlm_p1hc_readiness_fixture_v1 import DOGE_INSTRUMENT_META


@pytest.fixture
def ticker_fail(monkeypatch):
    calls = {"n": 0}

    def _boom(*_a, **_k):
        calls["n"] += 1
        raise AssertionError("unexpected public ticker fetch in automatic strategy path")

    monkeypatch.setattr(
        "research_charts.hlm_instrument_precision_v1.fetch_linear_last_price_public",
        _boom,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_price_snapshot_v1.fetch_linear_last_price_public",
        _boom,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_conditional_prepare_v1.fetch_live_price_snapshot",
        _boom,
    )
    return calls


def _preview_hedge_open() -> dict:
    return {
        "symbol": "DOGEUSDT",
        "status": "PREVIEW",
        "live_setup_id": "hlm-doge-live",
        "revision": 1,
        "strategy": {"planned_long_qty": "400", "entry_type": "Market"},
        "action_lines": [
            {
                "live_line_ref": "L-hedge",
                "hedge_action": "hedge_open_50",
                "trigger_direction": "down",
                "trigger_price_exchange": "0.095",
            }
        ],
    }


def _snap_b() -> LiveExchangeSnapshot:
    return LiveExchangeSnapshot(
        symbol="DOGEUSDT",
        data_source="EXCHANGE",
        variant="B",
        long_qty=Decimal("400"),
        short_qty=Decimal("0"),
        long_avg=Decimal("0.10"),
        short_avg=None,
        planned_q0=Decimal("400"),
        open_orders=[],
    )


def test_p2_automatic_hedge_prepare_skips_public_ticker(ticker_fail, monkeypatch):
    monkeypatch.setattr(
        "research_charts.hlm_instrument_precision_v1.get_instrument_meta",
        lambda sym, allow_fetch=True: dict(DOGE_INSTRUMENT_META),
    )
    monkeypatch.setattr("research_charts.hlm_live_p6_real_gate_v1.real_execution_armed", lambda: False)
    preview = _preview_hedge_open()
    line = preview["action_lines"][0]
    out = prepare_line_order(
        line=line,
        preview=preview,
        snap=_snap_b(),
        session_doc={"trade_generation": 1},
        strategy_automatic_tick=True,
    )
    assert ticker_fail["n"] == 0
    assert out.get("ok") is True


def test_p2_manual_hedge_prepare_still_uses_ticker_when_missing_last(monkeypatch):
    calls = {"n": 0}

    def _fetch(sym: str) -> Decimal | None:
        calls["n"] += 1
        return None

    monkeypatch.setattr(
        "research_charts.hlm_instrument_precision_v1.fetch_linear_last_price_public",
        _fetch,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_price_snapshot_v1.fetch_linear_last_price_public",
        _fetch,
    )
    monkeypatch.setattr(
        "research_charts.hlm_instrument_precision_v1.get_instrument_meta",
        lambda sym, allow_fetch=True: dict(DOGE_INSTRUMENT_META),
    )
    monkeypatch.setattr("research_charts.hlm_live_p6_real_gate_v1.real_execution_armed", lambda: False)
    preview = _preview_hedge_open()
    line = preview["action_lines"][0]
    out = prepare_line_order(
        line=line,
        preview=preview,
        snap=_snap_b(),
        session_doc={"trade_generation": 1},
        strategy_automatic_tick=False,
    )
    assert calls["n"] >= 1
    assert out.get("blocked") is True
    assert out.get("error") == "stale_or_missing_last_price"


def test_p2_dynamic_be_without_mark_price():
    acct = HlmAccountingState(
        hedge_setup_id="hlm-doge-test",
        symbol="DOGEUSDT",
        original_main_position_qty=Decimal("400"),
        long_qty=Decimal("400"),
        long_avg=Decimal("0.10"),
        short_qty=Decimal("200"),
        short_avg=Decimal("0.11"),
        realized_gross_pnl=Decimal("0"),
        fees_paid=Decimal("0.05"),
        funding_net=Decimal("0"),
        fill_count=2,
        ledger_revision="p2-rev",
        data_source="WORKER",
        accounting_status="ok",
    )
    snap = HlmPositionSnapshot(
        hedge_setup_id="hlm-doge-test",
        symbol="DOGEUSDT",
        data_source=DATA_SOURCE_EXCHANGE,
        bias="NEUTRAL",
        snapshot_timestamp="2026-01-01T00:00:00Z",
        long_position=None,
        short_position=None,
        mark_price=None,
        original_main_position_qty=Decimal("400"),
        snapshot_status="ACTIVE",
    )
    out = plan_dynamic_be_exit_sync(
        symbol="DOGEUSDT",
        setup_id="hlm-doge-test",
        accounting=acct,
        position_snapshot=snap,
        calculated_at="2026-01-01T00:00:00Z",
        exit_levels={},
        existing_legs={},
    )
    assert out.get("combined_be", {}).get("calculation_status") == "ok"


@pytest.fixture
def p2_rehedge_env(tmp_path, monkeypatch):
    from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache
    from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation

    apply_hlm_test_isolation(monkeypatch, tmp_path)
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_SCOPE", "initial_p1hfg")
    monkeypatch.setenv("HLM_REHEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setenv("HLM_LIVE_MOCK_EXECUTION", "1")
    monkeypatch.setenv("HLM_TRADE_COORDINATOR_ENFORCEMENT", "0")
    clear_instrument_cache_for_tests()
    prime_instrument_cache("DOGEUSDT", dict(DOGE_INSTRUMENT_META))


def test_p2_rehedge_exchange_reject_preserved(p2_rehedge_env, monkeypatch):
    monkeypatch.setattr(
        "research_charts.hlm_live_partial_tp_bind_v1.fetch_open_order_rows",
        lambda *a, **k: [],
    )

    def _submit(_prep):
        return {
            "ok": False,
            "actual_exchange_writes": 1,
            "confirm": {"ok": False, "status": "Rejected", "ret_msg": "trigger price invalid"},
        }

    doc = {
        "symbol": "DOGEUSDT",
        "live_setup_id": "hlm-doge-live",
        "trade_generation": 1,
        "preview_revision": 1,
        "real_session_active": True,
        "hedge_close_25_fill_confirmed": True,
        "order_map": {"tp1": {"hedge_action": "hedge_close_25", "order_id": "pt-1"}},
        "hedge_lifecycle_p1hfg": {
            **merge_lifecycle({}),
            "hedge_cum_filled_qty": "200",
            "hedge_state": "HEDGE_FILLED",
            "first_tp_done": False,
            "tp_state": TP_ACTIVE,
            "tp_ack": True,
            "tp_submitted_qty": "100",
            "tp_order_id": "pt-1",
        },
    }
    preview = {
        "symbol": "DOGEUSDT",
        "revision": 1,
        "action_lines": [
            {"live_line_ref": "rh1", "hedge_action": "re_hedge_50", "trigger_price_exchange": "0.04300", "trigger_direction": "down"},
            {"live_line_ref": "tp1", "hedge_action": "hedge_close_25", "trigger_price_exchange": "0.04400"},
        ],
    }
    out = process_automatic_rehedge_v1(
        symbol="DOGEUSDT",
        live_setup_id="hlm-doge-live",
        session_doc=doc,
        preview=preview,
        accounting=SimpleNamespace(long_qty=Decimal("400"), short_qty=Decimal("200")),
        executor=MagicMock(),
        submit_rehedge_fn=_submit,
    )
    assert out.get("skipped") is False
    assert doc["hedge_lifecycle_p1hfg"]["rehedge_state"] == REHEDGE_REJECTED


def test_p2_rehedge_conditional_accept_preserved(p2_rehedge_env, monkeypatch):
    monkeypatch.setattr(
        "research_charts.hlm_live_partial_tp_bind_v1.fetch_open_order_rows",
        lambda *a, **k: [{"orderId": "rh-new", "side": "Sell", "qty": "100"}],
    )

    def _submit(_prep):
        return {
            "ok": True,
            "actual_exchange_writes": 1,
            "confirm": {"conditional_confirmed": True, "order_id": "rh-new"},
        }

    doc = {
        "symbol": "DOGEUSDT",
        "live_setup_id": "hlm-doge-live",
        "trade_generation": 1,
        "preview_revision": 1,
        "real_session_active": True,
        "hedge_close_25_fill_confirmed": True,
        "order_map": {"tp1": {"hedge_action": "hedge_close_25", "order_id": "pt-1"}},
        "hedge_lifecycle_p1hfg": {
            **merge_lifecycle({}),
            "hedge_cum_filled_qty": "200",
            "hedge_state": "HEDGE_FILLED",
            "first_tp_done": False,
            "tp_state": TP_ACTIVE,
            "tp_ack": True,
            "tp_submitted_qty": "100",
            "tp_order_id": "pt-1",
        },
    }
    preview = {
        "symbol": "DOGEUSDT",
        "revision": 1,
        "action_lines": [
            {"live_line_ref": "rh1", "hedge_action": "re_hedge_50", "trigger_price_exchange": "0.04300", "trigger_direction": "down"},
            {"live_line_ref": "tp1", "hedge_action": "hedge_close_25", "trigger_price_exchange": "0.04400"},
        ],
    }
    out = process_automatic_rehedge_v1(
        symbol="DOGEUSDT",
        live_setup_id="hlm-doge-live",
        session_doc=doc,
        preview=preview,
        accounting=SimpleNamespace(long_qty=Decimal("400"), short_qty=Decimal("200")),
        executor=MagicMock(),
        submit_rehedge_fn=_submit,
    )
    assert out.get("skipped") is False
    assert out.get("actual_exchange_writes") == 1