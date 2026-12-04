"""P1H — REAL long limit entry drag amend (price-only, no cancel/replace)."""

from __future__ import annotations

import json
import os
from decimal import Decimal
from unittest.mock import MagicMock

import pytest


@pytest.fixture(autouse=True)
def _clear_exchange_write_forbid(monkeypatch):
    for key in (
        "HLM_FORBID_LIVE_EXCHANGE_WRITES",
        "HLM_AUDIT_READ_ONLY",
        "HLM_DIAGNOSTIC_READ_ONLY",
        "HLM_IN_PROCESS_DIAGNOSTIC",
    ):
        monkeypatch.delenv(key, raising=False)
    if os.environ.get("PYTEST_CURRENT_TEST") and os.environ.get("HLM_TEST_ISOLATION_ACTIVE") == "1":
        monkeypatch.setenv("HLM_TEST_ALLOW_EXCHANGE_MOCK", "1")

from fixed_cycle_hedge_bot.order_manager import BybitOrderManager
from research_charts.hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
from research_charts.hlm_live_entry_amend_v1 import entry_amend_preflight
from research_charts.hlm_live_real_execution_v1 import HlmLiveRealExecutor
from research_charts.hlm_live_real_session_v1 import HlmLiveRealSession


class _AmendCaptureOM(BybitOrderManager):
    def __init__(self, open_orders=None):
        super().__init__("", "")
        self.posts: list[tuple[str, dict]] = []
        self._open = list(open_orders or [])

    def _post(self, path: str, body: str, timeout: int = 10):
        data = json.loads(body)
        self.posts.append((path, data))
        return {"retCode": 0, "retMsg": "OK", "result": {"orderId": data.get("orderId") or "oid-1"}}

    def fetch_open_orders(self, symbol, category="linear"):
        return self._open

    def fetch_open_orders_direct(self, symbol, timeout=5, order_filter=None):
        return self._open


def test_amend_preflight_requires_open_order():
    doc = {
        "entry_submit_status": "EXCHANGE_ACCEPTED",
        "pending_entry_session_active": True,
        "order_map": {LIVE_ENTRY_REF: {"order_link_id": "h:1:2"}},
    }
    pre = entry_amend_preflight(
        symbol="DOGEUSDT",
        setup_id="hlm-doge-live",
        session=doc,
        open_orders=[],
        new_price_raw=Decimal("0.054"),
    )
    assert not pre.get("ok")
    assert pre.get("reason") == "no_open_entry_order_on_exchange"


def test_amend_transport_price_only(monkeypatch):
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setattr(
        "research_charts.hlm_live_real_execution_v1._wait_for_order_terminal",
        lambda *a, **k: {"ok": True, "terminal_confirmed": True, "status": "New"},
    )
    om = _AmendCaptureOM()
    ex = HlmLiveRealExecutor(order_manager=om)
    out = ex.submit_entry_limit_amend(symbol="DOGEUSDT", order_id="ex-oid-9", price="0.05420")
    assert out.get("ok")
    assert out.get("actual_exchange_writes") == 1
    assert len(om.posts) == 1
    path, body = om.posts[0]
    assert path == "/v5/order/amend"
    assert body == {"category": "linear", "symbol": "DOGEUSDT", "orderId": "ex-oid-9", "price": "0.05420"}
    assert "qty" not in body


@pytest.fixture
def _safe_entry_amend_prices(monkeypatch):
    import time

    from research_charts.hlm_limit_amend_quotes_v1 import LimitAmendQuoteSnapshot

    quotes = LimitAmendQuoteSnapshot(
        symbol="DOGEUSDT",
        best_bid=Decimal("0.054"),
        best_ask=Decimal("0.057"),
        last_price=Decimal("0.055"),
        source="test",
        fetched_at=time.time(),
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_entry_amend_v1.fetch_limit_amend_quote_snapshot",
        lambda sym, order_manager=None, max_age_sec=2.0: quotes,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_order_terminal_v1.resolve_order_terminal",
        lambda *a, **k: {"ok": True, "terminal_confirmed": True, "status": "New"},
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_real_execution_v1._wait_for_order_terminal",
        lambda *a, **k: {"ok": True, "terminal_confirmed": True, "status": "New"},
    )


def test_session_amend_no_cancel_replace(monkeypatch, tmp_path, _safe_entry_amend_prices):
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_EXEC_DATA_DIR", str(tmp_path))
    from research_charts.hlm_live_real_store_v1 import save_real_session
    from research_charts.hlm_live_store_v1 import save_preview

    sym, sid = "DOGEUSDT", "hlm-doge-test-live"
    save_preview(
        {
            "symbol": sym,
            "live_setup_id": sid,
            "revision": 3,
            "strategy": {"planned_long_qty": "400", "entry_type": "Limit", "limit_price": "0.05416"},
            "readiness": {"variant": "A"},
            "action_lines": [],
        },
        root=tmp_path,
    )
    save_real_session(
        {
            "symbol": sym,
            "live_setup_id": sid,
            "entry_submit_status": "EXCHANGE_ACCEPTED",
            "pending_entry_session_active": True,
            "order_map": {LIVE_ENTRY_REF: {"order_id": "ex-oid-9", "order_link_id": "h:1:2"}},
        },
        root=tmp_path,
    )
    open_row = {
        "orderId": "ex-oid-9",
        "orderLinkId": "h:1:2",
        "orderStatus": "New",
        "side": "Buy",
        "orderType": "Limit",
        "positionIdx": 1,
        "price": "0.05416",
        "qty": "400",
        "leavesQty": "400",
    }
    om = _AmendCaptureOM(open_orders=[open_row])
    om.fetch_positions = MagicMock(return_value={"ok": True, "long": [], "short": []})
    sess = HlmLiveRealSession.open(sym, sid, preview_root=tmp_path)
    sess.executor = HlmLiveRealExecutor(order_manager=om)
    out = sess.execute_main_entry_limit_amend(new_limit_price="0.05600")
    assert out.get("ok")
    assert out.get("actual_exchange_writes") == 1
    amend_posts = [p for p in om.posts if p[0] == "/v5/order/amend"]
    cancel_posts = [p for p in om.posts if "/cancel" in p[0] or "cancel" in json.dumps(p[1]).lower()]
    assert len(amend_posts) == 1
    assert not cancel_posts
    assert amend_posts[0][1]["orderId"] == "ex-oid-9"


def test_price_update_uses_amend_when_open(monkeypatch, tmp_path, _safe_entry_amend_prices):
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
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
            "pending_entry_session_active": True,
            "entry_submit_status": "UNKNOWN_RECONCILIATION_REQUIRED",
            "order_map": {LIVE_ENTRY_REF: {"order_link_id": "h:bb600d70:6b6742d2"}},
        },
        root=tmp_path,
    )
    open_row = {
        "orderId": "bybit-99",
        "orderLinkId": "h:bb600d70:6b6742d2",
        "orderStatus": "New",
        "side": "Buy",
        "orderType": "Limit",
        "positionIdx": 1,
        "price": "0.05416",
        "qty": "400",
        "leavesQty": "400",
    }
    om = _AmendCaptureOM(open_orders=[open_row])
    sess = HlmLiveRealSession.open(sym, sid, preview_root=tmp_path)
    sess.executor = HlmLiveRealExecutor(order_manager=om)
    out = sess.execute_main_entry_price_update(new_limit_price="0.05600")
    assert out.get("ok")
    assert any(p[0] == "/v5/order/amend" for p in om.posts)