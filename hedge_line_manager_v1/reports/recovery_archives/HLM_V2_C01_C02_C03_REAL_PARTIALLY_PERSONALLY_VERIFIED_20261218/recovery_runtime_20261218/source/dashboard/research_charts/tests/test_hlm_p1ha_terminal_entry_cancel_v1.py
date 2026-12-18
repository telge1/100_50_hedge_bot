"""P1H-A — terminal entry cancel reconciliation."""

from __future__ import annotations

import json
from decimal import Decimal
from unittest.mock import MagicMock

import pytest

from fixed_cycle_hedge_bot.order_manager import BybitOrderManager
from research_charts.hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
from research_charts.hlm_live_entry_submit_v1 import entry_allows_live_session
from research_charts.hlm_live_entry_terminal_reconcile_v1 import (
    classify_entry_terminal,
    reconcile_entry_lifecycle_session,
    recover_terminal_cancelled_entry_operator,
    resolve_entry_order_link_generation,
)
from research_charts.hlm_live_conditional_prepare_v1 import prepare_main_long_open
from research_charts.hlm_live_entry_dedup_v1 import assess_entry_start_dedup
from research_charts.hlm_live_pending_entry_v1 import pending_entry_session_active


def test_limit_unknown_does_not_promote_real_session():
    assert entry_allows_live_session("UNKNOWN_RECONCILIATION_REQUIRED", adopt=False, entry_type="Limit") is False
    assert entry_allows_live_session("ORDER_CONFIRMED", adopt=False, entry_type="Limit") is True


def test_classify_cancelled_no_fill():
    outcome, meta = classify_entry_terminal(
        history_row={
            "orderId": "oid-1",
            "orderLinkId": "h:1:2",
            "orderStatus": "Cancelled",
            "cumExecQty": "0",
            "cancelType": "CancelByUser",
            "price": "0.05",
        },
        terminal_probe=None,
        open_row=None,
        long_qty=Decimal("0"),
    )
    assert outcome == "cancelled_no_fill"
    assert meta["order_id"] == "oid-1"


def test_reconcile_releases_session_on_cancel(monkeypatch, tmp_path):
    monkeypatch.setenv("HLM_LIVE_REAL_EXEC_DATA_DIR", str(tmp_path))
    from research_charts.hlm_live_real_store_v1 import save_real_session
    from research_charts.hlm_live_store_v1 import save_preview

    sym, sid = "DOGEUSDT", "hlm-doge-test-live"
    save_preview(
        {"symbol": sym, "live_setup_id": sid, "revision": 1, "strategy": {"entry_type": "Limit", "planned_long_qty": "400"}},
        root=tmp_path,
    )
    save_real_session(
        {
            "symbol": sym,
            "live_setup_id": sid,
            "real_session_active": True,
            "entry_submit_status": "DEFINITIVELY_REJECTED",
            "last_entry_actual_exchange_writes": 1,
            "order_map": {LIVE_ENTRY_REF: {"order_id": "", "order_link_id": "h:old:1"}},
        },
        root=tmp_path,
    )

    class _OM(BybitOrderManager):
        def __init__(self):
            super().__init__("", "")

        def fetch_open_orders(self, symbol, category="linear"):
            return []

        def fetch_order_history(self, symbol, category="linear", order_id=None, order_link_id=None, limit=20):
            return [
                {
                    "orderId": "71a51520-dff7-4cc4-8615-69e5b7d10de7",
                    "orderLinkId": "h:old:1",
                    "orderStatus": "Cancelled",
                    "cumExecQty": "0",
                    "leavesQty": "0",
                    "cancelType": "CancelByUser",
                    "price": "0.05416",
                    "qty": "400",
                }
            ]

    ex = MagicMock()
    ex._om_or_load.return_value = _OM()
    ex.reconcile_positions.return_value = {"positions": {"ok": True, "long": [{"size": "0", "positionIdx": 1}], "short": []}}

    from research_charts.hlm_live_real_store_v1 import load_real_session

    sess = load_real_session(sym, sid, root=tmp_path)
    out = reconcile_entry_lifecycle_session(
        symbol=sym,
        live_setup_id=sid,
        session=sess,
        executor=ex,
        exec_root=tmp_path,
        operator="test",
    )
    assert out.get("released") is True
    after = load_real_session(sym, sid, root=tmp_path)
    assert after.get("real_session_active") is False
    assert LIVE_ENTRY_REF not in (after.get("order_map") or {})
    assert after.get("entry_submit_status") == "ENTRY_TERMINAL_CANCELLED"
    assert after.get("entry_order_link_generation") == 2
    assert not pending_entry_session_active(after)
    dedup = assess_entry_start_dedup(after, setup_id=sid, open_orders=[], long_qty=0)
    assert not dedup.get("blocked")


def test_new_entry_link_generation_increments():
    from research_charts.hlm_live_order_link_v1 import hedge_line_order_link_id

    sid = "hlm-doge-test-live"
    link1 = hedge_line_order_link_id(sid, "live-entry", generation=1, hedge_action="main_long_open")
    link2 = hedge_line_order_link_id(sid, "live-entry", generation=2, hedge_action="main_long_open")
    assert link1 != link2
    assert resolve_entry_order_link_generation({"entry_order_link_generation": 2}) == 2


def test_operator_recovery_blocks_if_open_order(monkeypatch, tmp_path):
    monkeypatch.setenv("HLM_LIVE_REAL_EXEC_DATA_DIR", str(tmp_path))
    out = recover_terminal_cancelled_entry_operator(
        symbol="DOGEUSDT",
        live_setup_id="hlm-x-live",
        operator="test",
        reason="test",
        exchange_snapshot={"entry_open_matches": 1, "long_qty": 0, "short_qty": 0},
    )
    assert not out.get("ok")
    assert out.get("reason") == "exchange_entry_order_still_open"