"""P1HE-B — limit amend bid/ask validation, drag audit, exchange write guard."""

from __future__ import annotations

import json
import time
from decimal import Decimal
from unittest.mock import MagicMock

import pytest

from fixed_cycle_hedge_bot.order_manager import BybitOrderManager
from research_charts.hlm_exchange_write_guard_v1 import (
    assert_hlm_exchange_write_allowed,
    exchange_writes_explicitly_forbidden,
    HlmExchangeWriteForbidden,
)
from research_charts.hlm_limit_amend_quotes_v1 import (
    LimitAmendQuoteSnapshot,
    assess_limit_amend_immediate_execution,
)
from research_charts.hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
from research_charts.hlm_live_entry_amend_v1 import entry_amend_preflight
from research_charts.hlm_live_real_execution_v1 import HlmLiveRealExecutor
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation


def _open_buy_row(*, price: str = "0.05416", oid: str = "ex-1") -> dict:
    return {
        "orderId": oid,
        "orderLinkId": "h:1:2",
        "orderStatus": "New",
        "side": "Buy",
        "orderType": "Limit",
        "positionIdx": 1,
        "price": price,
        "qty": "400",
        "leavesQty": "400",
    }


@pytest.fixture
def _quotes(monkeypatch):
    def _set(bid: str, ask: str):
        q = LimitAmendQuoteSnapshot(
            symbol="DOGEUSDT",
            best_bid=Decimal(bid),
            best_ask=Decimal(ask),
            last_price=Decimal("0.055"),
            source="test",
            fetched_at=time.time(),
        )
        monkeypatch.setattr(
            "research_charts.hlm_live_entry_amend_v1.fetch_limit_amend_quote_snapshot",
            lambda sym, order_manager=None, max_age_sec=2.0: q,
        )
        return q

    return _set


def test_buy_limit_down_resting_passes_preflight(_quotes):
    _quotes("0.054", "0.057")
    doc = {
        "entry_submit_status": "EXCHANGE_ACCEPTED",
        "pending_entry_session_active": True,
        "order_map": {LIVE_ENTRY_REF: {"order_id": "ex-1", "confirmed_limit_price": "0.05416"}},
    }
    pre = entry_amend_preflight(
        symbol="DOGEUSDT",
        setup_id="hlm-doge-live",
        session=doc,
        open_orders=[_open_buy_row()],
        new_price_raw=Decimal("0.053"),
    )
    assert pre.get("ok")
    assert not pre.get("confirm_required")


def test_buy_limit_up_below_ask_passes(_quotes):
    _quotes("0.054", "0.057")
    doc = {
        "pending_entry_session_active": True,
        "entry_submit_status": "EXCHANGE_ACCEPTED",
        "order_map": {LIVE_ENTRY_REF: {"order_id": "ex-1"}},
    }
    pre = entry_amend_preflight(
        symbol="DOGEUSDT",
        setup_id="hlm-doge-live",
        session=doc,
        open_orders=[_open_buy_row()],
        new_price_raw=Decimal("0.056"),
    )
    assert pre.get("ok")
    assert not pre.get("confirm_required")


def test_buy_limit_at_or_above_ask_requires_confirm(_quotes):
    _quotes("0.054", "0.057")
    doc = {
        "pending_entry_session_active": True,
        "entry_submit_status": "EXCHANGE_ACCEPTED",
        "order_map": {LIVE_ENTRY_REF: {"order_id": "ex-1", "confirmed_limit_price": "0.05416"}},
    }
    pre = entry_amend_preflight(
        symbol="DOGEUSDT",
        setup_id="hlm-doge-live",
        session=doc,
        open_orders=[_open_buy_row()],
        new_price_raw=Decimal("0.057"),
    )
    assert not pre.get("ok")
    assert pre.get("confirm_required")
    assert pre.get("revert_price") == "0.05416"


def test_stale_quotes_fail_closed(monkeypatch):
    old = LimitAmendQuoteSnapshot(
        symbol="DOGEUSDT",
        best_bid=Decimal("0.054"),
        best_ask=Decimal("0.057"),
        last_price=Decimal("0.055"),
        source="test",
        fetched_at=time.time() - 30,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_entry_amend_v1.fetch_limit_amend_quote_snapshot",
        lambda *a, **k: old,
    )
    doc = {
        "pending_entry_session_active": True,
        "entry_submit_status": "EXCHANGE_ACCEPTED",
        "order_map": {LIVE_ENTRY_REF: {"order_id": "ex-1"}},
    }
    pre = entry_amend_preflight(
        symbol="DOGEUSDT",
        setup_id="hlm-doge-live",
        session=doc,
        open_orders=[_open_buy_row()],
        new_price_raw=Decimal("0.053"),
    )
    assert not pre.get("ok")
    assert pre.get("reason") == "stale_or_missing_bid_ask"


def test_sell_limit_lte_bid_confirm():
    q = LimitAmendQuoteSnapshot(
        symbol="DOGEUSDT",
        best_bid=Decimal("0.054"),
        best_ask=Decimal("0.057"),
        last_price=Decimal("0.055"),
        source="test",
        fetched_at=time.time(),
    )
    cross = assess_limit_amend_immediate_execution(side="Sell", rounded_price=Decimal("0.054"), quotes=q)
    assert cross.get("confirm_required")


class _AmendCaptureOM(BybitOrderManager):
    def __init__(self, open_orders=None):
        super().__init__("", "")
        self.posts: list[tuple[str, dict]] = []
        self._open = list(open_orders or [])

    def fetch_open_orders(self, symbol, category="linear"):
        return list(self._open)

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


def test_write_guard_blocks_audit_read_only(monkeypatch):
    monkeypatch.setenv("HLM_AUDIT_READ_ONLY", "1")
    assert exchange_writes_explicitly_forbidden()
    with pytest.raises(HlmExchangeWriteForbidden):
        assert_hlm_exchange_write_allowed(operation="entry_limit_amend")


def test_write_guard_blocks_isolation_without_mock(monkeypatch, tmp_path):
    apply_hlm_test_isolation(monkeypatch, tmp_path)
    assert exchange_writes_explicitly_forbidden()


def test_write_guard_allows_mock_under_forbid(monkeypatch, tmp_path):
    apply_hlm_test_isolation(monkeypatch, tmp_path)
    monkeypatch.setenv("HLM_TEST_ALLOW_EXCHANGE_MOCK", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    om = _AmendCaptureOM(
        open_orders=[
            {
                "orderId": "ex-oid-9",
                "orderStatus": "New",
                "price": "0.05420",
                "leavesQty": "400",
            }
        ]
    )
    ex = HlmLiveRealExecutor(order_manager=om)
    out = ex.submit_entry_limit_amend(symbol="DOGEUSDT", order_id="ex-oid-9", price="0.05420")
    assert out.get("ok")
    assert len(om.posts) == 1


def test_stale_prepared_drag_zero_writes(monkeypatch, tmp_path):
    from research_charts.hlm_exit_service_v1 import handle_exit_chart_event
    from research_charts.hlm_live_real_store_v1 import save_real_session

    iso = apply_hlm_test_isolation(monkeypatch, tmp_path)
    sym, setup = "DOGEUSDT", "hlm-doge-test"
    sid = f"{setup}-live"
    save_real_session(
        {
            "symbol": sym,
            "live_setup_id": sid,
            "pending_entry_session_active": True,
            "entry_submit_status": "EXCHANGE_ACCEPTED",
            "entry_limit_price_exchange": "0.05416",
            "order_map": {LIVE_ENTRY_REF: {"order_id": "x", "confirmed_limit_price": "0.05416"}},
        },
        root=iso["real_exec"],
    )

    status = {"hedge_setup_id": setup, "symbol": sym}

    def _hlm_status(workspace, symbol=None):
        return status

    monkeypatch.setattr("research_charts.hlm_hedge_service_v1.hlm_status", _hlm_status)
    monkeypatch.setattr("research_charts.hlm_exit_service_v1.sync_exit_levels", lambda st: st)

    class Ws:
        symbol = sym

        def snapshot(self):
            return {"overlays": []}

    out = handle_exit_chart_event(
        Ws(),
        {
            "type": "drag",
            "overlay_id": f"hlm-exit:{setup}:long_limit_prepared",
            "symbol": sym,
            "price": "0.053",
        },
    )
    assert out.get("error") == "stale_prepared_overlay_after_real_start"
    assert out.get("chart_rollback")
    assert int(out.get("actual_exchange_writes") or 0) == 0