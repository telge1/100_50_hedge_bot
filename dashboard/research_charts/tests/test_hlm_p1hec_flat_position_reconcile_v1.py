"""P1HE-C — automatic flat position lifecycle reconciliation."""

from __future__ import annotations

import json
from decimal import Decimal
from unittest.mock import MagicMock

import pytest

from fixed_cycle_hedge_bot.order_manager import BybitOrderManager
from research_charts.hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
from research_charts.hlm_live_entry_dedup_v1 import assess_entry_start_dedup
from research_charts.hlm_live_flat_position_reconcile_v1 import (
    FLAT_RECONCILE_STATUS,
    assess_flat_release_eligibility,
    build_flat_reconcile_snapshot,
    can_skip_flat_reconcile_on_priority_confirmed_long,
    needs_flat_position_lifecycle_reconcile,
    reconcile_flat_position_lifecycle_session,
)
from research_charts.hlm_live_order_link_v1 import hedge_line_order_link_id
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation


def _flat_snap(**kw):
    base = {
        "ok": True,
        "long_qty": 0.0,
        "short_qty": 0.0,
        "open_orders_total": 0,
        "entry_open_matches": 0,
        "positions_ok": True,
        "open_orders_ok": True,
    }
    base.update(kw)
    return base


def _session(**kw):
    sess = {
        "symbol": "DOGEUSDT",
        "live_setup_id": "hlm-doge-test-live",
        "real_session_active": True,
        "entry_submit_status": "ORDER_CONFIRMED",
        "entry_order_link_generation": 3,
        "entry_terminal_outcome": "cancelled_no_fill",
        "order_map": {
            LIVE_ENTRY_REF: {
                "order_id": "ex-filled-1",
                "order_link_id": "h:bb600d70:25501f53:g3",
                "confirmed_limit_price": "0.055",
            }
        },
        "last_entry_actual_exchange_writes": 1,
    }
    sess.update(kw)
    return sess


def test_needs_flat_when_order_confirmed_real_active():
    assert needs_flat_position_lifecycle_reconcile(_session())
    assert not needs_flat_position_lifecycle_reconcile(_session(entry_submit_status=FLAT_RECONCILE_STATUS))
    assert not needs_flat_position_lifecycle_reconcile(_session(entry_amend_inflight=True))


def test_can_skip_flat_reconcile_on_priority_confirmed_long():
    sess = _session()
    assert needs_flat_position_lifecycle_reconcile(sess)
    assert can_skip_flat_reconcile_on_priority_confirmed_long(
        priority_ws_fill=True,
        promoted_long_qty=Decimal("400"),
        session=sess,
    )
    assert not can_skip_flat_reconcile_on_priority_confirmed_long(
        priority_ws_fill=False,
        promoted_long_qty=Decimal("400"),
        session=sess,
    )
    assert not can_skip_flat_reconcile_on_priority_confirmed_long(
        priority_ws_fill=True,
        promoted_long_qty=Decimal("0"),
        session=sess,
    )


def test_assess_flat_release_rules():
    sess = _session()
    assert assess_flat_release_eligibility(session=sess, exchange_snapshot=_flat_snap())["ok"]
    assert (
        assess_flat_release_eligibility(session=sess, exchange_snapshot=_flat_snap(short_qty=10.0))["reason"]
        == "position_not_flat"
    )
    assert (
        assess_flat_release_eligibility(session=sess, exchange_snapshot=_flat_snap(open_orders_total=1))["reason"]
        == "open_orders_remain"
    )
    assert (
        assess_flat_release_eligibility(session=sess, exchange_snapshot={"ok": False})["reason"]
        == "incomplete_exchange_snapshot"
    )
    assert (
        assess_flat_release_eligibility(session=_session(entry_submit_inflight=True), exchange_snapshot=_flat_snap())[
            "reason"
        ]
        == "entry_submit_inflight"
    )


class _HistOM(BybitOrderManager):
    def fetch_order_history(self, symbol, category="linear", order_id=None, order_link_id=None, limit=20):
        return [
            {
                "orderId": "ex-filled-1",
                "orderLinkId": "h:bb600d70:25501f53:g3",
                "orderStatus": "Filled",
                "cumExecQty": "200",
                "price": "0.055",
            }
        ]


def test_flat_reconcile_releases_session(monkeypatch, tmp_path):
    iso = apply_hlm_test_isolation(monkeypatch, tmp_path)
    monkeypatch.setenv("HLM_TEST_ALLOW_EXCHANGE_MOCK", "1")
    from research_charts.hlm_live_real_store_v1 import save_real_session
    from research_charts.hlm_live_store_v1 import save_preview

    sym, sid = "DOGEUSDT", "hlm-doge-test-live"
    save_preview(
        {"symbol": sym, "live_setup_id": sid, "revision": 1, "strategy": {"entry_type": "Limit", "planned_long_qty": "200"}},
        root=iso["preview"],
    )
    save_real_session(_session(), root=iso["real_exec"])
    ex = MagicMock()
    hist_om = _HistOM("", "")
    monkeypatch.setattr(
        "hlm.reconciliation.flat_position_lifecycle._readonly_history_order_manager",
        lambda executor=None: hist_om,
    )

    out = reconcile_flat_position_lifecycle_session(
        symbol=sym,
        live_setup_id=sid,
        session=_session(),
        executor=ex,
        exec_root=iso["real_exec"],
        exchange_snapshot=_flat_snap(),
        strict_entry_fill_proof=True,
        operator="test",
    )
    assert out.get("released")
    from research_charts.hlm_live_real_store_v1 import load_real_session

    after = load_real_session(sym, sid, root=iso["real_exec"])
    assert after.get("real_session_active") is False
    assert after.get("entry_submit_status") == FLAT_RECONCILE_STATUS
    assert LIVE_ENTRY_REF not in (after.get("order_map") or {})
    assert after.get("entry_order_link_generation") == 4
    archives = after.get("terminal_entry_records") or []
    assert archives[-1].get("prior_session_terminal_outcome") == "cancelled_no_fill"
    dedup = assess_entry_start_dedup(after, setup_id=sid, open_orders=[], long_qty=0)
    assert not dedup.get("blocked")


def test_flat_reconcile_idempotent(monkeypatch, tmp_path):
    iso = apply_hlm_test_isolation(monkeypatch, tmp_path)
    from research_charts.hlm_live_real_store_v1 import save_real_session, load_real_session

    sym, sid = "DOGEUSDT", "hlm-doge-test-live"
    released = _session(
        real_session_active=False,
        entry_submit_status=FLAT_RECONCILE_STATUS,
        order_map={},
    )
    save_real_session(released, root=iso["real_exec"])
    out = reconcile_flat_position_lifecycle_session(
        symbol=sym,
        live_setup_id=sid,
        session=load_real_session(sym, sid, root=iso["real_exec"]),
        exchange_snapshot=_flat_snap(),
        exec_root=iso["real_exec"],
    )
    assert out.get("skipped") == "already_flat_reconciled"


def test_new_order_link_after_generation_bump():
    sid = "hlm-doge-test-live"
    g3 = hedge_line_order_link_id(sid, "live-entry", generation=3, hedge_action="main_long_open")
    g4 = hedge_line_order_link_id(sid, "live-entry", generation=4, hedge_action="main_long_open")
    assert g3 != g4


def test_bundled_snapshot_zero_extra_fetch():
    positions = {"ok": True, "long": [{"size": "0", "positionIdx": 1}], "short": [{"size": "0", "positionIdx": 2}]}
    orders = {"ok": True, "orders": []}
    snap = build_flat_reconcile_snapshot(
        symbol="DOGEUSDT",
        live_setup_id="hlm-x-live",
        session=_session(),
        positions_bundle=positions,
        open_orders_bundle=orders,
    )
    assert snap.get("source") == "bundled"
    assert snap.get("long_qty") == 0.0


def test_dual_flat_cancels_owned_orders_before_flat_release(monkeypatch):
    from research_charts.hlm_reconciliation_runtime_shim_v1 import _wire_reconciliation_runtime_ports

    _wire_reconciliation_runtime_ports()
    cancel_calls: list[str] = []

    def _cancel_setup_orders(_executor, *, symbol: str, setup_id: str, live_setup_id: str) -> dict:
        cancel_calls.append(setup_id)
        return {"ok": True, "cancelled": ["cr-1"], "actual_exchange_writes": 1}

    from hlm.reconciliation.reconciliation_runtime_ports import install_reconciliation_runtime_ports

    install_reconciliation_runtime_ports(cancel_all_setup_orders_real=_cancel_setup_orders)

    sess = _session()
    sess["position_authority"] = {"long_state": "CONFIRMED_FLAT", "short_state": "CONFIRMED_FLAT"}
    positions = {"ok": True, "long": [{"size": "0", "positionIdx": 1}], "short": [{"size": "0", "positionIdx": 2}]}
    orders_blocked = {
        "ok": True,
        "orders": [{"orderId": "cr-1", "orderLinkId": "h:bb600d70:close-rest:g3"}],
    }
    snap_blocked = build_flat_reconcile_snapshot(
        symbol="DOGEUSDT",
        live_setup_id="hlm-doge-test-live",
        session=sess,
        positions_bundle=positions,
        open_orders_bundle=orders_blocked,
    )
    snap_clear = _flat_snap(open_orders_total=0, entry_open_matches=0)

    monkeypatch.setattr(
        "hlm.reconciliation.flat_position_lifecycle.prefetch_exchange_snapshot",
        lambda *_a, **_k: snap_clear,
    )
    monkeypatch.setattr(
        "hlm.reconciliation.flat_position_lifecycle._verify_entry_generation_filled",
        lambda **_k: {"ok": True, "history": {"orderId": "ex-filled-1"}},
    )
    monkeypatch.setattr(
        "hlm.reconciliation.flat_position_lifecycle._apply_flat_session_release",
        lambda *a, **k: None,
    )
    monkeypatch.setattr(
        "hlm.reconciliation.flat_position_lifecycle.retire_worker_trade_for_completed_session",
        lambda **_k: None,
    )

    out = reconcile_flat_position_lifecycle_session(
        symbol="DOGEUSDT",
        live_setup_id="hlm-doge-test-live",
        session=sess,
        executor=object(),
        exchange_snapshot=snap_blocked,
        positions_bundle=positions,
        open_orders_bundle=orders_blocked,
        worker_state=None,
    )
    assert cancel_calls == ["hlm-doge-test"]
    assert (out.get("owned_order_cancel") or {}).get("ok") is True
    assert out.get("actual_exchange_writes") == 1


def test_write_guard_blocks_executor_submit(monkeypatch):
    monkeypatch.setenv("HLM_AUDIT_READ_ONLY", "1")
    from research_charts.hlm_live_real_execution_v1 import HlmLiveRealExecutor

    ex = HlmLiveRealExecutor(order_manager=MagicMock())
    out = ex.submit_entry_limit_amend(symbol="DOGEUSDT", order_id="x", price="0.1")
    assert out.get("reason") == "exchange_write_guard"
    assert out.get("actual_exchange_writes") == 0