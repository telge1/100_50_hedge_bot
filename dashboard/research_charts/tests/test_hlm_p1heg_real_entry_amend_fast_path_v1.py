"""P1HE-G — REAL entry limit amend fast path (fake transport only)."""

from __future__ import annotations

import json
import os
import time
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
from research_charts.hlm_live_entry_amend_confirm_v1 import confirm_entry_limit_amend
from research_charts.hlm_live_order_terminal_v1 import resolve_order_terminal
from research_charts.hlm_live_pending_entry_v1 import pending_entry_pre_amend_reconcile
from research_charts.hlm_live_real_execution_v1 import HlmLiveRealExecutor
from research_charts.hlm_live_real_session_v1 import HlmLiveRealSession


class _FastAmendOM(BybitOrderManager):
    def __init__(self, open_orders=None):
        super().__init__("", "")
        self.posts: list[tuple[str, dict]] = []
        self._open = list(open_orders or [])
        self.open_fetch_calls = 0

    def _post(self, path: str, body: str, timeout: int = 10):
        data = json.loads(body)
        self.posts.append((path, data))
        if path == "/v5/order/amend":
            oid = str(data.get("orderId") or "")
            px = data.get("price")
            for row in self._open:
                if str(row.get("orderId") or "") == oid and px is not None:
                    row["price"] = px
        return {"retCode": 0, "retMsg": "OK", "result": {"orderId": data.get("orderId") or "oid-1"}}

    def fetch_open_orders(self, symbol, category="linear"):
        self.open_fetch_calls += 1
        return list(self._open)

    def fetch_open_orders_direct(self, symbol, timeout=5, order_filter=None):
        return self.fetch_open_orders(symbol)


@pytest.fixture
def _safe_entry_amend_prices(monkeypatch):
    from research_charts.hlm_limit_amend_quotes_v1 import LimitAmendQuoteSnapshot

    quotes = LimitAmendQuoteSnapshot(
        symbol="DOGEUSDT",
        best_bid=Decimal("0.054"),
        best_ask=Decimal("0.057"),
        last_price=Decimal("0.055"),
        source="test",
        fetched_at=time.time(),
    )
    def _fresh_quotes(sym, order_manager=None, max_age_sec=2.0):
        return LimitAmendQuoteSnapshot(
            symbol="DOGEUSDT",
            best_bid=Decimal("0.054"),
            best_ask=Decimal("0.057"),
            last_price=Decimal("0.055"),
            source="test",
            fetched_at=time.time(),
        )

    import research_charts.hlm_limit_amend_quotes_v1 as quotes_mod
    import research_charts.hlm_live_entry_amend_v1 as amend_mod

    quotes_mod.fetch_limit_amend_quote_snapshot = _fresh_quotes  # type: ignore[assignment]
    amend_mod.fetch_limit_amend_quote_snapshot = _fresh_quotes  # type: ignore[assignment]


def test_confirm_new_price_immediate_no_terminal_poll():
    open_row = {
        "orderId": "ex-oid-9",
        "orderLinkId": "h:1:2",
        "orderStatus": "New",
        "side": "Buy",
        "orderType": "Limit",
        "positionIdx": 1,
        "price": "0.05378",
        "qty": "200",
        "leavesQty": "200",
    }
    om = _FastAmendOM(open_orders=[open_row])
    sleeps: list[float] = []

    def _no_long_sleep(sec: float) -> None:
        if sec > 0.2:
            sleeps.append(sec)
        return None

    import research_charts.hlm_live_entry_amend_confirm_v1 as confirm_mod

    orig_sleep = confirm_mod.time.sleep
    confirm_mod.time.sleep = _no_long_sleep  # type: ignore[assignment]
    try:
        t0 = time.monotonic()
        out = confirm_entry_limit_amend(
            om,
            symbol="DOGEUSDT",
            order_id="ex-oid-9",
            order_link_id="h:1:2",
            expected_price="0.05378",
            expected_qty="200",
            open_orders=[open_row],
            timeout=0.5,
        )
        elapsed = time.monotonic() - t0
    finally:
        confirm_mod.time.sleep = orig_sleep  # type: ignore[assignment]
    assert out.get("price_confirmed") is True
    assert out.get("normalized_status") == "new"
    assert elapsed < 0.35
    assert not sleeps


def test_pre_amend_reconcile_skips_terminal_poll():
    doc = {
        "entry_submit_status": "EXCHANGE_ACCEPTED",
        "pending_entry_session_active": True,
        "order_map": {LIVE_ENTRY_REF: {"order_id": "ex-oid-9", "order_link_id": "h:1:2"}},
    }
    open_row = {
        "orderId": "ex-oid-9",
        "orderLinkId": "h:1:2",
        "orderStatus": "New",
        "price": "0.05416",
        "leavesQty": "200",
    }
    out = pending_entry_pre_amend_reconcile(
        symbol="DOGEUSDT",
        live_setup_id="hlm-doge-test-live",
        doc=doc,
        open_orders=[open_row],
    )
    assert out.get("ok")
    assert out.get("open_row")


def test_session_amend_fast_path_no_resolve_order_terminal(monkeypatch, tmp_path, _safe_entry_amend_prices):
    monkeypatch.setattr(
        "research_charts.hlm_live_entry_amend_confirm_v1.confirm_entry_limit_amend",
        lambda om, **kw: {
            "ok": True,
            "price_confirmed": True,
            "status": "New",
            "normalized_status": "new",
            "via": "test_stub",
        },
    )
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
            "strategy": {"planned_long_qty": "200", "entry_type": "Limit", "limit_price": "0.05403"},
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
        "price": "0.05403",
        "qty": "200",
        "leavesQty": "200",
    }
    om = _FastAmendOM(open_orders=[open_row])
    om.fetch_positions = MagicMock(return_value={"ok": True, "long": [], "short": []})
    sess = HlmLiveRealSession.open(sym, sid, preview_root=tmp_path)
    sess.executor = HlmLiveRealExecutor(order_manager=om)
    terminal_timeouts: list[float] = []

    def _track_terminal(*_a, **kw):
        terminal_timeouts.append(float(kw.get("timeout") or 0))
        return {"ok": True, "terminal_confirmed": False, "status": "New"}

    monkeypatch.setattr(
        "research_charts.hlm_live_order_terminal_v1.resolve_order_terminal",
        _track_terminal,
    )
    out = sess.execute_main_entry_limit_amend(new_limit_price="0.05378")
    assert out.get("ok")
    assert out.get("price") == "0.05378"
    assert out.get("timing", {}).get("rest_reads") is not None
    assert not any(t >= 4.0 for t in terminal_timeouts)
    assert om.open_fetch_calls <= 4
    out2 = sess.execute_main_entry_limit_amend(new_limit_price="0.05350")
    assert out2.get("ok")
    amend_posts = [p for p in om.posts if p[0] == "/v5/order/amend"]
    assert len(amend_posts) == 2
    assert amend_posts[0][1]["orderId"] == amend_posts[1][1]["orderId"]


class _StalePriceAmendOM(_FastAmendOM):
    """Does not mutate open-book price after amend ACK (stale snapshot)."""

    def _post(self, path: str, body: str, timeout: int = 10):
        data = json.loads(body)
        self.posts.append((path, data))
        return {"retCode": 0, "retMsg": "OK", "result": {"orderId": data.get("orderId") or "oid-1"}}


def test_ack_without_price_confirm_unknown(monkeypatch):
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setattr("research_charts.hlm_live_entry_amend_confirm_v1.time.sleep", lambda _s: None)
    open_row = {
        "orderId": "ex-oid-9",
        "orderStatus": "New",
        "price": "0.05403",
        "leavesQty": "200",
    }
    om = _StalePriceAmendOM(open_orders=[open_row])
    ex = HlmLiveRealExecutor(order_manager=om)
    out = ex.submit_entry_limit_amend(
        symbol="DOGEUSDT",
        order_id="ex-oid-9",
        price="0.05378",
        expected_qty="200",
        open_orders=None,
    )
    assert out.get("exchange_success")
    assert not out.get("ok")
    assert out.get("status") == "UNKNOWN_RECONCILIATION_REQUIRED"


def test_session_amend_fast_abort_when_entry_already_filled(monkeypatch, tmp_path, _safe_entry_amend_prices):
    """Filled long must not enter heavy lifecycle reconcile on stale amend drag."""
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_EXEC_DATA_DIR", str(tmp_path))
    from research_charts.hlm_live_real_store_v1 import save_real_session
    from research_charts.hlm_live_store_v1 import save_preview

    sym, sid = "DOGEUSDT", "hlm-doge-fill-abort-live"
    save_preview(
        {
            "symbol": sym,
            "live_setup_id": sid,
            "revision": 3,
            "strategy": {"planned_long_qty": "200", "entry_type": "Limit", "limit_price": "0.05403"},
            "readiness": {"variant": "A"},
            "action_lines": [],
        },
        root=tmp_path,
    )
    save_real_session(
        {
            "symbol": sym,
            "live_setup_id": sid,
            "entry_submit_status": "ORDER_CONFIRMED",
            "entry_limit_price_exchange": "0.05403",
            "pending_entry_session_active": False,
            "order_map": {
                LIVE_ENTRY_REF: {
                    "order_id": "ex-oid-filled",
                    "confirmed_limit_price": "0.05403",
                }
            },
        },
        root=tmp_path,
    )
    reconcile_calls: list[str] = []

    def _must_not_reconcile(**_kw):
        reconcile_calls.append("lifecycle")
        raise AssertionError("reconcile_entry_lifecycle_session must not run on terminal fill abort")

    monkeypatch.setattr(
        "research_charts.hlm_live_entry_terminal_reconcile_v1.reconcile_entry_lifecycle_session",
        _must_not_reconcile,
    )
    om = _FastAmendOM(open_orders=[])
    sess = HlmLiveRealSession.open(sym, sid, preview_root=tmp_path)
    sess.executor = HlmLiveRealExecutor(order_manager=om)
    out = sess.execute_main_entry_limit_amend(new_limit_price="0.05378")
    assert not out.get("ok")
    assert out.get("fast_fill_amend_abort") is True
    assert out.get("chart_rollback") is True
    assert out.get("revert_price") == "0.05403"
    assert out.get("actual_exchange_writes") == 0
    assert not reconcile_calls
    assert not [p for p in om.posts if p[0] == "/v5/order/amend"]