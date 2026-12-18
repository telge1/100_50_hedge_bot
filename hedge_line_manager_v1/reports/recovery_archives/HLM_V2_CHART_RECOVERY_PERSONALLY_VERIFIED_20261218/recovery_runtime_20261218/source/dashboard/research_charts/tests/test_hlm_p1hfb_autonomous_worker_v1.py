"""P1HF-B — autonomous worker + WS-first entry fill (isolated fake exchange)."""

from __future__ import annotations

import json
from decimal import Decimal
from unittest.mock import MagicMock

import pytest

from research_charts.hlm_autonomous_hedge_readiness_v1 import compute_hedge_readiness_observe
from research_charts.hlm_autonomous_worker_v1 import (
    MESSAGE_QUEUE,
    _WAKE_QUEUE,
    inject_ws_message_for_tests,
    reconcile_owned_session,
    start_autonomous_worker_background,
    stop_autonomous_worker,
)
from research_charts.hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
from research_charts.hlm_live_real_store_v1 import resolve_real_exec_dir, save_real_session
from research_charts.hlm_live_ws_entry_fill_v1 import match_execution_to_owned_session, reset_entry_fill_accumulators
from research_charts.hlm_order_ownership_v1 import setup_order_link_id
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from research_charts.hlm_fast_execution_v1 import classify_raw_execution


@pytest.fixture
def p1hfb_env(tmp_path, monkeypatch):
    paths = apply_hlm_test_isolation(monkeypatch, tmp_path / "iso")
    worker_dir = paths["ud"] / "hlm_worker"
    worker_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr("research_charts.hlm_worker_status_v1.worker_data_dir", lambda: worker_dir)
    root = paths["root"]
    monkeypatch.setenv("HLM_LIVE_PREVIEW_ENABLED", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setenv("HLM_AUTONOMOUS_WORKER_ENABLED", "1")
    monkeypatch.setenv("HLM_AUTONOMOUS_OBSERVE_ONLY", "1")
    monkeypatch.setenv("HLM_AUTONOMOUS_WS_ENABLED", "0")
    monkeypatch.setenv("HLM_ALLOW_STATE_WRITES", "1")
    reset_entry_fill_accumulators()
    MESSAGE_QUEUE.clear()
    _WAKE_QUEUE.clear()
    yield root
    stop_autonomous_worker()


def _pending_session_doc(*, sym: str, sid: str, gen: int, link: str, oid: str) -> dict:
    return {
        "symbol": sym,
        "live_setup_id": sid,
        "entry_submit_status": "EXCHANGE_ACCEPTED",
        "entry_order_link_generation": gen,
        "pending_entry_session_active": True,
        "real_session_active": False,
        "order_map": {LIVE_ENTRY_REF: {"order_id": oid, "order_link_id": link}},
    }


def _fake_raw(exec_id: str, *, link: str, oid: str, qty: str, side: str = "Buy"):
    seen: set[str] = set()
    return classify_raw_execution(
        {
            "symbol": "DOGEUSDT",
            "execId": exec_id,
            "orderId": oid,
            "orderLinkId": link,
            "side": side,
            "execType": "Trade",
            "execQty": qty,
            "execPrice": "0.05",
            "execTime": "1700000001000",
            "positionIdx": 1,
        },
        source="fast",
        seen_exec_ids=seen,
    )


def test_singleton_worker_start_idempotent(p1hfb_env):
    assert start_autonomous_worker_background() is True
    assert start_autonomous_worker_background() is True


def test_ws_entry_fill_matches_pending_generation(p1hfb_env):
    sid = "hlm-dogeusdt-test-live"
    setup = sid.replace("-live", "")
    gen = 3
    link = setup_order_link_id(setup, "live-entry", generation=gen)
    doc = _pending_session_doc(sym="DOGEUSDT", sid=sid, gen=gen, link=link, oid="oid-1")
    save_real_session(doc)
    raw = _fake_raw("e1", link=link, oid="oid-1", qty="80")
    assert raw is not None
    verdict = match_execution_to_owned_session(raw, symbol="DOGEUSDT", live_setup_id=sid, doc=doc)
    assert verdict["matched"] is True
    assert verdict["cum_exec_qty_session"] == "80"


def test_stale_generation_quarantine(p1hfb_env):
    sid = "hlm-dogeusdt-test-live"
    setup = sid.replace("-live", "")
    link = setup_order_link_id(setup, "live-entry", generation=2)
    doc = _pending_session_doc(sym="DOGEUSDT", sid=sid, gen=5, link=link, oid="oid-2")
    raw = _fake_raw("e2", link=link, oid="oid-2", qty="10")
    verdict = match_execution_to_owned_session(raw, symbol="DOGEUSDT", live_setup_id=sid, doc=doc)
    assert verdict["matched"] is False
    assert verdict["quarantine"] is True


def test_partial_fill_hedge_readiness_observe_only(p1hfb_env, monkeypatch):
    preview = {
        "symbol": "DOGEUSDT",
        "status": "PREVIEW",
        "execution_locked": True,
        "strategy": {"planned_long_qty": "200", "preparation_mode": "full_hedge"},
        "action_lines": [{"live_line_ref": "hedge-50", "hedge_action": "hedge_open_50", "sim_drawing_id": "d1"}],
    }
    r80 = compute_hedge_readiness_observe(preview=preview, long_qty=Decimal("80"), symbol="DOGEUSDT")
    assert Decimal(r80["target_hedge_open_50_qty"]) == Decimal("40")
    assert "hedge_execution_gate_off" in r80["blockers"]
    assert r80["hedge_execution_would_run"] is False
    assert r80["observe_only"] is True
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_ENABLED", "1")
    r80g = compute_hedge_readiness_observe(preview=preview, long_qty=Decimal("80"), symbol="DOGEUSDT")
    assert r80g["hedge_execution_would_run"] is True
    r200 = compute_hedge_readiness_observe(preview=preview, long_qty=Decimal("200"), symbol="DOGEUSDT")
    assert Decimal(r200["target_hedge_open_50_qty"]) == Decimal("100")


def test_entry_only_blocks_hedge_readiness(p1hfb_env):
    preview = {
        "symbol": "DOGEUSDT",
        "strategy": {"planned_long_qty": "200", "preparation_mode": "entry_only"},
        "action_lines": [],
    }
    r = compute_hedge_readiness_observe(preview=preview, long_qty=Decimal("200"), symbol="DOGEUSDT")
    assert r["entry_only"] is True
    assert r["hedge_execution_would_run"] is False


def test_ws_wake_without_browser_reconcile_writes_zero(p1hfb_env, monkeypatch):
    sid = "hlm-dogeusdt-test-live"
    setup = sid.replace("-live", "")
    gen = 1
    link = setup_order_link_id(setup, "live-entry", generation=gen)
    doc = _pending_session_doc(sym="DOGEUSDT", sid=sid, gen=gen, link=link, oid="oid-3")
    save_real_session(doc)
    msg = {
        "topic": "execution.fast.linear",
        "data": [
            {
                "symbol": "DOGEUSDT",
                "execId": "ex-wake-1",
                "orderId": "oid-3",
                "orderLinkId": link,
                "side": "Buy",
                "execType": "Trade",
                "execQty": "200",
                "execPrice": "0.05",
                "execTime": "1700000002000",
            }
        ],
    }
    wakes = inject_ws_message_for_tests(msg)
    assert len(wakes) >= 1

    fake_exec = MagicMock()
    fake_exec.reconcile_positions.return_value = {
        "positions": {"ok": True, "long": [{"size": "200", "positionIdx": 1}]}
    }
    fake_exec._om_or_load.return_value = fake_exec
    fake_exec.fetch_open_orders.return_value = []

    monkeypatch.setattr(
        "research_charts.hlm_live_real_session_v1.HlmLiveRealSession.open",
        lambda *a, **k: MagicMock(executor=fake_exec, preview={"strategy": {"planned_long_qty": "200", "entry_type": "Limit"}}),
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_pending_entry_v1.reconcile_pending_entry_session",
        lambda **kw: {
            "ok": True,
            "promoted_to_real_session": True,
            "actual_exchange_writes": 0,
        },
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_flat_position_reconcile_v1.needs_flat_position_lifecycle_reconcile",
        lambda _doc: False,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_real_session_v1.real_session_active",
        lambda sym, lsid: True,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_real_worker_bridge_v1.process_real_worker_tick",
        lambda **kw: {"ok": True, "actual_exchange_writes": 0, "observe_only": True},
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_store_v1.load_preview",
        lambda *a, **k: {
            "symbol": "DOGEUSDT",
            "strategy": {"planned_long_qty": "200", "preparation_mode": "full_hedge"},
            "action_lines": [{"hedge_action": "hedge_open_50", "live_line_ref": "h1", "sim_drawing_id": "x"}],
        },
    )

    out = reconcile_owned_session("DOGEUSDT", sid, wake_hint=wakes[0])
    assert out["actual_exchange_writes"] == 0
    assert out["hedge_readiness"]["observe_only"] is True


def test_duplicate_exec_id_ignored(p1hfb_env):
    sid = "hlm-dogeusdt-test-live"
    setup = sid.replace("-live", "")
    link = setup_order_link_id(setup, "live-entry", generation=1)
    doc = _pending_session_doc(sym="DOGEUSDT", sid=sid, gen=1, link=link, oid="oid-dup")
    seen: set[str] = set()
    raw1 = classify_raw_execution(
        {
            "symbol": "DOGEUSDT",
            "execId": "dup-1",
            "orderId": "oid-dup",
            "orderLinkId": link,
            "side": "Buy",
            "execType": "Trade",
            "execQty": "10",
            "execPrice": "0.05",
        },
        source="fast",
        seen_exec_ids=seen,
    )
    raw2 = classify_raw_execution(
        {
            "symbol": "DOGEUSDT",
            "execId": "dup-1",
            "orderId": "oid-dup",
            "orderLinkId": link,
            "side": "Buy",
            "execType": "Trade",
            "execQty": "10",
            "execPrice": "0.05",
        },
        source="fast",
        seen_exec_ids=seen,
    )
    assert raw1 is not None and raw2 is not None
    assert raw2.duplicate is True
    v1 = match_execution_to_owned_session(raw1, symbol="DOGEUSDT", live_setup_id=sid, doc=doc)
    v2 = match_execution_to_owned_session(raw2, symbol="DOGEUSDT", live_setup_id=sid, doc=doc)
    assert v1["matched"] is True
    assert v2["matched"] is False