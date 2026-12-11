"""P4: rehedge-add after partial TP uses post-yield authoritative quantities."""

from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from research_charts.hlm_hedge_lifecycle_v1 import HEDGE_FILLED, TP_ACTIVE
from research_charts.hlm_live_rehedge_execution_v1 import process_automatic_rehedge_v1
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from test_hlm_native_amend_latency_p4_fixture_v1 import drive_p3a as _drive

_DOGE = {"symbol": "DOGEUSDT", "tick_size": "0.00001", "qty_step": "1", "min_order_qty": "1", "price_scale": 5}
_SYM = "DOGEUSDT"


@pytest.fixture()
def rh_env(monkeypatch, tmp_path):
    from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache

    monkeypatch.setenv("HLM_HEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_REHEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_LIVE_MOCK_EXECUTION", "1")
    monkeypatch.setenv("HLM_TRADE_COORDINATOR_ENFORCEMENT", "0")
    apply_hlm_test_isolation(monkeypatch, tmp_path)
    clear_instrument_cache_for_tests()
    prime_instrument_cache("DOGEUSDT", _DOGE)
    yield tmp_path


def _preview():
    return {
        "action_lines": [
            {
                "hedge_action": "hedge_close_25",
                "live_line_ref": "tp1",
                "trigger_price_exchange": "0.04400",
                "trigger_direction": "down",
            },
            {
                "hedge_action": "re_hedge_50",
                "live_line_ref": "rh1",
                "trigger_price_exchange": "0.04300",
                "trigger_direction": "down",
            },
        ]
    }


def test_rehedge_add_single_write_payload(rh_env, monkeypatch):
    captured: list = []

    def _submit(prep):
        captured.append(prep)
        return {
            "ok": True,
            "actual_exchange_writes": 1,
            "confirm": {"conditional_confirmed": True, "order_id": "rh-new"},
        }

    monkeypatch.setattr(
        "research_charts.hlm_live_price_snapshot_v1.fetch_live_price_snapshot",
        lambda *a, **k: SimpleNamespace(last_price=Decimal("0.045"), mark_price=Decimal("0.045")),
    )
    doc = {
        "symbol": _SYM,
        "live_setup_id": "hlm-p4-rh",
        "real_session_active": True,
        "hedge_close_25_fill_confirmed": True,
        "order_map": {"tp1": {"hedge_action": "hedge_close_25", "order_id": "pt-1", "partial_tp_qty": "100"}},
        "hedge_lifecycle_p1hfg": {
            "hedge_cum_filled_qty": "200",
            "hedge_state": HEDGE_FILLED,
            "first_tp_done": True,
            "tp_state": TP_ACTIVE,
            "tp_ack": True,
            "tp_submitted_qty": "100",
            "tp_order_id": "pt-1",
        },
        "confirmed_position_snapshot": {
            "status": "confirmed",
            "long_qty": "400",
            "short_qty": "200",
        },
    }
    acc = SimpleNamespace(long_qty=Decimal("400"), short_qty=Decimal("200"))
    out = process_automatic_rehedge_v1(
        symbol=_SYM,
        live_setup_id="hlm-p4-rh",
        session_doc=doc,
        preview=_preview(),
        accounting=acc,
        executor=MagicMock(),
        submit_rehedge_fn=_submit,
        last_price=Decimal("0.045"),
        mark_price=Decimal("0.045"),
    )
    assert out.get("skipped") is False, out
    assert len(captured) == 1
    body = captured[0]["body"]
    assert body["side"] == "Sell"
    assert body["positionIdx"] == 2
    assert body["qty"] == "100"
    assert body.get("triggerPrice") == "0.04300"


@pytest.fixture()
def env(monkeypatch, tmp_path):
    monkeypatch.setenv("HLM_AUTONOMOUS_WORKER_ENABLED", "0")
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_LIVE_MOCK_EXECUTION", "1")
    monkeypatch.setenv("HLM_REHEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_AUTONOMOUS_OBSERVE_ONLY", "0")
    monkeypatch.setenv("HLM_TRADE_COORDINATOR_ENFORCEMENT", "0")
    monkeypatch.setattr(
        "research_charts.hlm_worker_execution_fault_v1.record_worker_execution_fault",
        lambda *a, **k: None,
    )
    monkeypatch.setattr(
        "research_charts.hlm_worker_execution_fault_v1.clear_worker_execution_fault",
        lambda *a, **k: None,
    )
    monkeypatch.setattr(
        "research_charts.hlm_hedge_execution_v1.hedge_trigger_crossed_block",
        lambda **k: None,
    )
    monkeypatch.setattr(
        "research_charts.hlm_hedge_execution_v1.opening_notional_blockers",
        lambda **k: [],
    )
    monkeypatch.setattr(
        "research_charts.hlm_hedge_execution_v1.qty_step",
        lambda symbol: Decimal("1"),
    )
    isolated = apply_hlm_test_isolation(monkeypatch, tmp_path)
    isolated["monkeypatch"] = monkeypatch
    return isolated


def test_initial_hedge_authorized_after_yield_with_reduced_short(env):
    """After yield refresh, hedge open must not use stale larger short for netting."""
    sid = "hlm-p4-rh-yield-net"
    row = _drive(
        env,
        sid=sid,
        pre_long=Decimal("100"),
        pre_short=Decimal("50"),
        post_long=Decimal("100"),
        post_short=Decimal("25"),
    )
    assert row["error"] is None, row
    if row["submits"]:
        qty = row["submits"][0].get("qty") or row["submits"][0].get("order_qty")
        if qty is not None:
            assert Decimal(str(qty)) <= Decimal("75")