"""P4: successful cooperative yield metadata on worker tick and reconcile output."""

from __future__ import annotations

from decimal import Decimal

import pytest

from test_hlm_native_amend_latency_p4_fixture_v1 import drive_p3a as _drive
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation


@pytest.fixture()
def env(monkeypatch, tmp_path):
    monkeypatch.setenv("HLM_AUTONOMOUS_WORKER_ENABLED", "0")
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_LIVE_MOCK_EXECUTION", "1")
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


def test_successful_yield_metadata_on_tick_and_reconcile(env):
    row = _drive(
        env,
        sid="hlm-p4-yield-telemetry",
        pre_long=Decimal("100"),
        pre_short=Decimal("0"),
        post_long=Decimal("100"),
        post_short=Decimal("0"),
    )
    assert row["error"] is None, row
    tick_meta = (row["tick"] or {}).get("cooperative_yield") or {}
    assert tick_meta.get("boundary") == "before_p1hfg"
    assert float(tick_meta.get("yield_gap_ms") or 0) >= 0
    post = tick_meta.get("post_yield_position") or {}
    assert post.get("confirmed") is True
    out_meta = (row["out"] or {}).get("cooperative_yield") or {}
    assert out_meta.get("boundary") == "before_p1hfg"


def test_cooperative_yield_toggle_env_off_still_completes_tick(env, monkeypatch):
    monkeypatch.setenv("HLM_COOPERATIVE_YIELD_ENABLED", "0")
    from research_charts.hlm_setup_cooperative_yield_v1 import cooperative_yield_enabled

    assert cooperative_yield_enabled() is False
    row = _drive(
        env,
        sid="hlm-p4-yield-disabled",
        pre_long=Decimal("100"),
        pre_short=Decimal("0"),
        post_long=Decimal("100"),
        post_short=Decimal("0"),
        yield_for_amend=False,
    )
    assert row["error"] is None, row
    assert (row["tick"] or {}).get("cooperative_yield") is None