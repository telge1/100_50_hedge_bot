"""P1G-D — failed entry recovery, state-aware dedup, transport intercept."""

from __future__ import annotations

import json
from unittest.mock import MagicMock

import pytest

from research_charts.hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
from research_charts.hlm_live_entry_dedup_v1 import (
    assess_entry_start_dedup,
    is_orphan_local_entry_mapping,
    prune_failed_entry_mapping,
)
from research_charts.hlm_live_orphan_entry_recovery_v1 import recover_orphan_live_entry_mapping
from research_charts.hlm_live_real_session_v1 import HlmLiveRealSession
from research_charts.hlm_live_p6_real_gate_v1 import real_execution_armed
from research_charts.hlm_live_real_execution_v1 import HlmLiveRealExecutor


def test_orphan_mapping_detected():
    doc = {
        "entry_submit_status": "DEFINITIVELY_REJECTED",
        "last_entry_actual_exchange_writes": 0,
        "order_map": {LIVE_ENTRY_REF: {"order_id": "", "order_link_id": "hlm-setup:x:live-entry"}},
    }
    assert is_orphan_local_entry_mapping(doc)


def test_orphan_not_block_retry(monkeypatch, tmp_path):
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_EXEC_DATA_DIR", str(tmp_path))
    from research_charts.hlm_live_real_store_v1 import save_real_session
    from research_charts.hlm_live_store_v1 import save_preview

    sym, sid = "DOGEUSDT", "hlm-doge-test-live"
    save_preview(
        {
            "symbol": sym,
            "live_setup_id": sid,
            "revision": 1,
            "strategy": {"planned_long_qty": "400", "entry_type": "Limit", "limit_price": "0.05"},
            "readiness": {"variant": "A"},
        },
        root=tmp_path,
    )
    save_real_session(
        {
            "symbol": sym,
            "live_setup_id": sid,
            "entry_submit_status": "DEFINITIVELY_REJECTED",
            "last_entry_actual_exchange_writes": 0,
            "order_map": {LIVE_ENTRY_REF: {"order_id": "", "order_link_id": "hlm-setup:x:live-entry"}},
        },
        root=tmp_path,
    )
    sess = HlmLiveRealSession.open(sym, sid, preview_root=tmp_path)
    ex = MagicMock()
    ex._om_or_load.return_value = MagicMock(fetch_open_orders=lambda *a, **k: [])
    ex.reconcile_positions.return_value = {"positions": {"ok": True, "long": [], "short": []}}
    ex.submit_prepared_order.return_value = {
        "ok": False,
        "blocked": True,
        "reason": "dry_run_blocked",
        "actual_exchange_writes": 0,
    }
    sess.executor = ex
    out = sess.execute_start(body={"user_confirmed_real_start": True})
    assert out.get("reason") != "entry_order_already_mapped"


def test_open_exchange_order_blocks(monkeypatch, tmp_path):
    doc = {
        "entry_submit_status": "ORDER_CONFIRMED",
        "last_entry_actual_exchange_writes": 1,
        "order_map": {LIVE_ENTRY_REF: {"order_id": "abc", "order_link_id": "h:1:2"}},
    }
    open_orders = [{"orderId": "abc", "orderLinkId": "h:1:2", "orderStatus": "New"}]
    out = assess_entry_start_dedup(
        doc,
        setup_id="hlm-doge-live",
        open_orders=open_orders,
        long_qty=0,
    )
    assert out.get("blocked") and out.get("reason") == "exchange_entry_order_open"


def test_pending_still_blocks_duplicate_start():
    doc = {
        "entry_submit_status": "EXCHANGE_ACCEPTED",
        "last_entry_actual_exchange_writes": 1,
        "order_map": {LIVE_ENTRY_REF: {"order_id": "abc", "order_link_id": "h:1:2"}},
    }
    out = assess_entry_start_dedup(doc, setup_id="hlm-doge-live", open_orders=[], long_qty=0)
    assert out.get("reason") == "pending_entry_session_active"


def test_unknown_status_blocks():
    doc = {
        "entry_submit_status": "UNKNOWN_RECONCILIATION_REQUIRED",
        "order_map": {LIVE_ENTRY_REF: {"order_id": "x", "order_link_id": "h:a:b"}},
        "last_entry_actual_exchange_writes": 1,
    }
    out = assess_entry_start_dedup(doc, setup_id="hlm-doge-live", open_orders=[], long_qty=0)
    assert out.get("blocked") and out.get("reason") == "pending_entry_session_active"


def test_prune_failed_submit_mapping():
    om = {LIVE_ENTRY_REF: {"order_id": "", "order_link_id": "z"}}
    assert prune_failed_entry_mapping(om, entry_submit_status="DEFINITIVELY_REJECTED", writes=0)
    assert LIVE_ENTRY_REF not in om


def test_recovery_removes_orphan(monkeypatch, tmp_path):
    monkeypatch.setenv("HLM_LIVE_REAL_EXEC_DATA_DIR", str(tmp_path))
    from research_charts.hlm_live_real_store_v1 import save_real_session

    sym, sid = "DOGEUSDT", "hlm-dogeusdt-baee881d-live"
    save_real_session(
        {
            "symbol": sym,
            "live_setup_id": sid,
            "entry_submit_status": "DEFINITIVELY_REJECTED",
            "last_entry_actual_exchange_writes": 0,
            "order_map": {LIVE_ENTRY_REF: {"order_id": "", "order_link_id": "hlm-setup:hlm-dogeusdt-baee881d:hline-live-entry-g1"}},
        },
        root=tmp_path,
    )
    out = recover_orphan_live_entry_mapping(
        symbol=sym,
        live_setup_id=sid,
        operator="pytest_p1gd",
        reason="test",
        exchange_snapshot={"entry_open_matches": 0, "long_qty": 0, "short_qty": 0},
        root=tmp_path,
    )
    assert out.get("ok")
    reloaded = json.loads((tmp_path / f"{sym}_{sid}_real_exec.json").read_text())
    assert LIVE_ENTRY_REF not in (reloaded.get("order_map") or {})
    assert reloaded.get("recovered_entry_mapping")


def test_canonical_limit_transport_intercept_after_orphan_retry(monkeypatch, tmp_path):
    """After orphan prune, START reaches CentralOrderOperations transport (intercept _post)."""
    import json

    from fixed_cycle_hedge_bot.order_manager import BybitOrderManager
    from research_charts.hlm_central_order_ops_bridge_v1 import central_ops_for_order_manager, dispatch_prepared_order
    from research_charts.hlm_order_ownership_v1 import setup_order_link_id

    class _PostCaptureOM(BybitOrderManager):
        def __init__(self):
            super().__init__("", "")
            self.posts: list[tuple[str, dict]] = []

        def _post(self, path: str, body: str, timeout: int = 10):
            data = json.loads(body)
            self.posts.append((path, data))
            return {"retCode": 0, "retMsg": "OK", "result": {"orderId": "test-order-id"}}

        def place_limit_order(self, payload):
            return self._post("/v5/order/create", payload.to_json())

    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_EXEC_DATA_DIR", str(tmp_path))
    om = _PostCaptureOM()
    link = setup_order_link_id("hlm-dogeusdt-baee881d", "main-long-open")
    prep = {
        "ok": True,
        "body": {
            "side": "Buy",
            "orderType": "Limit",
            "qty": "400",
            "price": "0.05484",
            "positionIdx": 1,
            "timeInForce": "GTC",
        },
    }
    result = dispatch_prepared_order(
        central_ops_for_order_manager(om),
        prep=prep,
        symbol="DOGEUSDT",
        order_link_id=link,
    )
    assert result.exchange_success
    assert om.posts
    body = om.posts[0][1]
    assert body["orderType"] == "Limit"
    assert str(body["qty"]) in ("400", "400.0")
    assert body["price"] == "0.05484"