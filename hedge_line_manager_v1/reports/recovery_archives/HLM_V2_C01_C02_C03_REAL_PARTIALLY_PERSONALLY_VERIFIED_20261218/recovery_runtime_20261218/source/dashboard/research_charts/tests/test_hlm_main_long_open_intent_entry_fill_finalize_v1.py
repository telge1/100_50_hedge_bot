"""Blocker fix 01 — MAIN_LONG_OPEN pending_intent completes on entry fill reconcile."""

from __future__ import annotations

from decimal import Decimal
from unittest.mock import MagicMock

import pytest

from research_charts.hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
from research_charts.hlm_live_pending_entry_v1 import reconcile_pending_entry_session
from research_charts.hlm_live_real_store_v1 import load_real_session, save_real_session
from research_charts.hlm_order_ownership_v1 import setup_order_link_id
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from research_charts.hlm_trade_coordinator_v1 import (
    ACTION_HEDGE_OPEN_50,
    ACTION_MAIN_LONG_OPEN,
    finalize_main_long_open_pending_intent_on_entry_confirmed,
    finalize_pending_intent_from_submit_out,
    require_coordinator_write_authorization,
    stage_pending_intent_for_write,
)


@pytest.fixture
def env(tmp_path, monkeypatch):
    paths = apply_hlm_test_isolation(monkeypatch, tmp_path)
    monkeypatch.setenv("HLM_TRADE_COORDINATOR_ENFORCEMENT", "1")
    monkeypatch.setenv("HLM_LIVE_PREVIEW_ENABLED", "1")
    return paths


def test_finalizer_fill_confirmed_not_ack_only(env):
    doc = {
        "pending_intent": {
            "action_id": "pi-test",
            "action": ACTION_MAIN_LONG_OPEN,
            "status": "acked",
        }
    }
    finalize_pending_intent_from_submit_out(
        session_doc=doc,
        symbol="DOGEUSDT",
        live_setup_id="hlm-doge-test-live",
        action=ACTION_MAIN_LONG_OPEN,
        submit_out={"fill_confirmed": True},
        action_id="pi-test",
    )
    assert doc["pending_intent"]["status"] == "completed"
    assert doc["pending_intent"]["outcome"] == "fill_confirmed"

    doc2 = {
        "pending_intent": {
            "action_id": "pi-ack",
            "action": ACTION_MAIN_LONG_OPEN,
            "status": "pending",
        }
    }
    finalize_pending_intent_from_submit_out(
        session_doc=doc2,
        symbol="DOGEUSDT",
        live_setup_id="hlm-doge-test-live",
        action=ACTION_MAIN_LONG_OPEN,
        submit_out={"ok": True, "confirm": {"order_id": "x"}},
        action_id="pi-ack",
    )
    assert doc2["pending_intent"]["status"] == "acked"


def test_reconcile_pending_entry_completes_intent_and_unblocks_hedge(env):
    sym = "DOGEUSDT"
    sid = "hlm-doge-intent-fix-live"
    base = sid.replace("-live", "")
    gen = 4
    link = setup_order_link_id(base, "live-entry", generation=gen)
    doc = {
        "symbol": sym,
        "live_setup_id": sid,
        "trade_generation": 1,
        "entry_submit_status": "EXCHANGE_ACCEPTED",
        "entry_order_link_generation": gen,
        "pending_entry_session_active": True,
        "real_session_active": False,
        "order_map": {LIVE_ENTRY_REF: {"order_id": "entry-oid-1", "order_link_id": link}},
        "pending_intent": {
            "schema": "p3_pending_intent_v1",
            "action_id": "tc-MAIN_LONG_OPEN-test01",
            "action": ACTION_MAIN_LONG_OPEN,
            "status": "acked",
            "outcome": "exchange_ack",
        },
    }
    save_real_session(doc)

    fake_om = MagicMock()
    fake_om.fetch_open_orders.return_value = []

    class _Exec:
        def _om_or_load(self):
            return fake_om

        def reconcile_positions(self, *, symbol: str):
            return {
                "ok": True,
                "positions": {
                    "ok": True,
                    "long": [{"symbol": sym, "positionIdx": 1, "size": "400", "side": "Buy"}],
                    "short": [],
                },
            }

    preview = {
        "symbol": sym,
        "live_setup_id": sid,
        "strategy": {"planned_long_qty": "400", "entry_type": "Limit", "preparation_mode": "full_hedge"},
        "action_lines": [{"hedge_action": "hedge_open_50", "live_line_ref": "h1", "sim_drawing_id": "d1"}],
    }
    out = reconcile_pending_entry_session(
        symbol=sym,
        live_setup_id=sid,
        doc=doc,
        executor=_Exec(),
        preview=preview,
        priority_ws_fill=True,
    )
    assert out.get("promoted_to_real_session") is True
    assert out.get("main_long_open_pending_intent", {}).get("status") == "completed"

    loaded = load_real_session(sym, sid) or {}
    assert loaded.get("entry_submit_status") == "ORDER_CONFIRMED"
    assert loaded.get("pending_intent", {}).get("status") == "completed"
    loaded["accounting"] = {"long_qty": "400", "short_qty": "0"}
    auth = require_coordinator_write_authorization(
        session_doc=loaded,
        symbol=sym,
        live_setup_id=sid,
        action=ACTION_HEDGE_OPEN_50,
        accounting_long=Decimal("400"),
        accounting_short=Decimal("0"),
        open_orders=[],
    )
    assert auth.get("authorized") is True


def test_entry_link_mismatch_does_not_clear_intent(env):
    doc = {
        "symbol": "DOGEUSDT",
        "live_setup_id": "hlm-doge-mismatch-live",
        "trade_generation": 1,
        "entry_order_link_generation": 1,
        "pending_intent": {
            "action_id": "pi-m",
            "action": ACTION_MAIN_LONG_OPEN,
            "status": "acked",
        },
    }
    fin = finalize_main_long_open_pending_intent_on_entry_confirmed(
        session_doc=doc,
        symbol="DOGEUSDT",
        live_setup_id="hlm-doge-mismatch-live",
        entry_order_id="oid",
        entry_order_link_id="wrong-link-id",
    )
    assert fin is not None
    assert fin.get("status") == "acked"