"""HLM-AUTO-V2 local test matrix (not live exchange)."""

from __future__ import annotations

from decimal import Decimal

import pytest

from research_charts.hlm_emergency_v1 import HlmEmergencyMode, plan_emergency_close_all, plan_emergency_hedge
from research_charts.hlm_execution_merge_v1 import ExecutionMergeBook, apply_merged_to_ledger, replay_merge_fixture
from research_charts.hlm_fast_execution_v1 import classify_raw_execution, ingest_ws_message
from research_charts.hlm_hedge_targets_v1 import (
    emergency_hedge_qty,
    initial_hedge_qty,
    partial_close_25_qty,
    re_hedge_target_qty,
)
from research_charts.hlm_order_ownership_v1 import filter_setup_orders, setup_order_link_id, zombie_candidates
from research_charts.hlm_recovery_v1 import PersistedExecDedupe
from research_charts.hlm_setup_actions_v1 import HEDGE_CLOSE_25, HEDGE_OPEN_50, MAIN_LONG_OPEN
from research_charts.hlm_setup_ledger_v1 import replay_ledger
from research_charts.hlm_simulation_accounting_v1 import cycle_b_state_after_step, fixture_doge_cycle_b
from research_charts.hlm_combined_be_v1 import compute_combined_be
from research_charts.hlm_exit_adapter_prepare_v1 import prepare_cancel_replace, prepare_full_long_tp_market


def test_initial_hedge_50_pct():
    q0 = Decimal("10000")
    assert initial_hedge_qty(q0) == Decimal("5000")


def test_partial_close_25pp_of_q0():
    q0 = Decimal("8000")
    assert partial_close_25_qty(q0) == Decimal("2000")


def test_re_hedge_target_not_blind_50():
    q0 = Decimal("10000")
    assert re_hedge_target_qty(q0, Decimal("2500")) == Decimal("2500")
    assert re_hedge_target_qty(q0, Decimal("5000")) == Decimal("0")


def test_emergency_hedge_gap_only():
    assert emergency_hedge_qty(Decimal("100"), Decimal("40")) == Decimal("60")
    assert emergency_hedge_qty(Decimal("100"), Decimal("100")) == Decimal("0")


def test_cycle_50_25_50_25_ledger():
    assert cycle_b_state_after_step(2).short_qty == Decimal("5000")
    assert cycle_b_state_after_step(3).short_qty == Decimal("2500")
    assert cycle_b_state_after_step(4).short_qty == Decimal("5000")
    assert cycle_b_state_after_step(5).short_qty == Decimal("2500")
    assert cycle_b_state_after_step(6).short_qty == Decimal("0")


def test_fast_full_merge_keeps_full_fee():
    seen: set[str] = set()
    fast_msg = {
        "topic": "execution.fast.linear",
        "data": [
            {
                "symbol": "BNBUSDT",
                "execId": "e1",
                "orderId": "o1",
                "side": "Buy",
                "execQty": "1",
                "execPrice": "600",
                "execType": "Trade",
                "execTime": "1700000000000",
            }
        ],
    }
    full_msg = {
        "topic": "execution.linear",
        "data": [
            {
                "symbol": "BNBUSDT",
                "execId": "e1",
                "orderId": "o1",
                "side": "Buy",
                "execQty": "1",
                "execPrice": "600",
                "execType": "Trade",
                "execTime": "1700000000000",
                "positionIdx": 1,
                "execFee": "0.33",
                "feeCurrency": "USDT",
            }
        ],
    }
    book = ExecutionMergeBook()
    book.ingest_message(fast_msg)
    book.ingest_message(full_msg)
    merged = book.merges["e1"]
    assert merged.fast_seen and merged.full_seen
    assert merged.fee == Decimal("0.33")


def test_duplicate_exec_id_ignored_on_replay():
    seen: set[str] = set()
    item = {
        "symbol": "DOGEUSDT",
        "execId": "dup-1",
        "execQty": "10",
        "execPrice": "0.1",
        "execType": "Trade",
    }
    a = classify_raw_execution(item, source="fast", seen_exec_ids=seen)
    b = classify_raw_execution(item, source="fast", seen_exec_ids=seen)
    assert a is not None and not a.duplicate
    assert b is not None and b.duplicate


def test_emergency_lock_100_100():
    plan = plan_emergency_hedge(
        symbol="DOGEUSDT",
        hedge_setup_id="s1",
        long_qty=Decimal("1000"),
        short_qty=Decimal("1000"),
    )
    assert plan.mode == HlmEmergencyMode.LOCKED_100
    assert plan.block_new_entries


def test_emergency_close_all_requires_failed_flag():
    plan = plan_emergency_close_all(
        symbol="DOGEUSDT",
        hedge_setup_id="s1",
        long_qty=Decimal("10"),
        short_qty=Decimal("5"),
        emergency_hedge_failed=True,
    )
    assert plan.mode == HlmEmergencyMode.CLOSE_ALL_ARMED
    assert plan.long_close_qty == Decimal("10")


def test_setup_order_filter_and_zombie():
    sid = "abc"
    orders = [
        {"orderId": "1", "orderLinkId": setup_order_link_id(sid, "hedge")},
        {"orderId": "2", "orderLinkId": "mlb-sync-other"},
    ]
    owned = filter_setup_orders(orders, sid)
    assert len(owned) == 1
    zombies = zombie_candidates(orders, sid, known_order_ids=set())
    assert len(zombies) == 1


def test_persisted_dedupe_restart(tmp_path, monkeypatch):
    monkeypatch.setenv("HLM_DEV_MODE", "1")
    monkeypatch.setenv("HLM_DEV_USER_DATA_DIR", str(tmp_path))
    store = PersistedExecDedupe("setup-x")
    assert store.mark("exec-a")
    store.save()
    store2 = PersistedExecDedupe("setup-x")
    assert store2.seen("exec-a")
    assert not store2.mark("exec-a")


def test_combined_be_after_each_fill_step():
    fills = fixture_doge_cycle_b()
    for step in range(1, len(fills) + 1):
        st = replay_ledger(
            sorted(fills, key=lambda f: (f.timestamp, f.execution_id))[:step],
            hedge_setup_id="hlm-sim-doge-cycle",
            symbol="DOGEUSDT",
        )
        be = compute_combined_be(st, None, calculated_at="2026-01-01T00:00:00Z")
        assert be.calculation_status in ("ok", "invalid_state", "missing_short")


def test_exit_prepare_no_submit():
    p = prepare_full_long_tp_market(
        symbol="DOGEUSDT",
        setup_id="s",
        qty=Decimal("100"),
        trigger_price=Decimal("0.07"),
    )
    assert p["prepare_only"] is True
    assert p["reduce_only"] is True
    cr = prepare_cancel_replace(
        leg="long_tp",
        symbol="DOGEUSDT",
        setup_id="s",
        existing_order_id="oid",
        new_trigger_price=Decimal("0.08"),
        qty=Decimal("100"),
    )
    assert cr["await_cancel_ack"] is True


def test_25_to_0_to_50_sequence_qty():
    q0 = Decimal("10000")
    after_50 = Decimal("5000")
    after_25 = after_50 - partial_close_25_qty(q0)
    assert after_25 == Decimal("2500")
    reopen = re_hedge_target_qty(q0, after_25)
    assert reopen == Decimal("2500")