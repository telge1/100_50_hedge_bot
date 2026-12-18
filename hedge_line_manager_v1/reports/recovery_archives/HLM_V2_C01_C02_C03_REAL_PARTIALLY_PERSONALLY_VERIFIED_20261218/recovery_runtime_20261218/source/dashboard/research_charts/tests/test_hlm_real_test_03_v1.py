"""HLM-REAL-TEST-03 — orderLinkId, GTC serialization, START semantics (no live Bybit)."""

from __future__ import annotations

import json

import pytest

from fixed_cycle_hedge_bot.order_cancel_scope_v1 import is_hlm_managed_order_link, partition_open_orders
from fixed_cycle_hedge_bot.order_manager import OrderPayload
from research_charts.hlm_live_conditional_prepare_v1 import prepare_main_long_open
from research_charts.hlm_live_entry_submit_v1 import classify_entry_submit
from research_charts.hlm_live_real_execution_v1 import HlmLiveRealExecutor
from research_charts.hlm_order_ownership_v1 import (
    BYBIT_ORDER_LINK_ID_MAX_LEN,
    order_belongs_to_setup,
    setup_order_link_id,
)
from research_charts.hlm_exit_remainder_apply_v1 import reconcile_initial_long_tp_setup_completion
from research_charts.hlm_setup_ledger_v1 import HlmAccountingState


def test_order_link_id_max_36_and_ownership():
    sid = "hlm-dogeusdt-baee881d"
    link = setup_order_link_id(sid, "main-long-open")
    assert len(link) <= BYBIT_ORDER_LINK_ID_MAX_LEN
    assert order_belongs_to_setup(link, sid)
    assert not order_belongs_to_setup(link, "other-setup")


def test_hedge_line_link_deterministic():
    from research_charts.hlm_live_order_link_v1 import hedge_line_order_link_id

    a = hedge_line_order_link_id("hlm-dogeusdt-baee881d-live", "ll-22c1b020b65a", generation=1)
    b = hedge_line_order_link_id("hlm-dogeusdt-baee881d-live", "ll-22c1b020b65a", generation=1)
    c = hedge_line_order_link_id("hlm-dogeusdt-baee881d-live", "ll-22c1b020b65a", generation=2)
    assert a == b
    assert a != c
    assert len(a) <= BYBIT_ORDER_LINK_ID_MAX_LEN
    assert order_belongs_to_setup(a, "hlm-dogeusdt-baee881d")


def test_limit_payload_includes_gtc():
    payload = OrderPayload(
        category="linear",
        symbol="DOGEUSDT",
        side="Buy",
        order_type="Limit",
        qty=400.0,
        price=0.05275,
        position_idx=1,
        order_link_id=setup_order_link_id("hlm-dogeusdt-baee881d", "main-long-open"),
        time_in_force="GTC",
    )
    body = json.loads(payload.to_json())
    assert body["timeInForce"] == "GTC"
    assert body["orderType"] == "Limit"
    assert len(body["orderLinkId"]) <= 36


def test_prepare_main_long_open_link_short():
    from decimal import Decimal
    from research_charts.hlm_instrument_precision_v1 import get_instrument_meta

    get_instrument_meta("DOGEUSDT", allow_fetch=True)
    prep = prepare_main_long_open(
        symbol="DOGEUSDT",
        live_setup_id="hlm-dogeusdt-baee881d-live",
        live_line_ref="live-entry",
        revision=1,
        entry_type="Limit",
        qty=Decimal("400"),
        limit_price=Decimal("0.05275"),
    )
    assert prep.get("ok")
    assert len(prep["order_link_id"]) <= BYBIT_ORDER_LINK_ID_MAX_LEN
    assert prep["body"]["timeInForce"] == "GTC"


class _FakeOM:
    def __init__(self, *, result=None, error=None):
        self.last_post_error = error
        self._result = result

    def place_limit_order(self, payload: OrderPayload):
        self.last_payload_json = payload.to_json()
        return self._result


def test_executor_surfaces_bybit_rejection(monkeypatch):
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setattr(
        "research_charts.hlm_live_real_execution_v1._wait_for_order_terminal",
        lambda *a, **k: {"ok": False, "reason": "skipped"},
    )
    link = setup_order_link_id("hlm-doge", "main-long-open")
    prep = {
        "ok": True,
        "order_link_id": link,
        "body": {
            "side": "Buy",
            "qty": "400",
            "orderType": "Limit",
            "price": "0.05275",
            "timeInForce": "GTC",
            "positionIdx": 1,
        },
    }
    om = _FakeOM(error={"retCode": 10001, "retMsg": "order link id too long"})
    ex = HlmLiveRealExecutor(order_manager=om)
    out = ex.submit_prepared_order(prep, symbol="DOGEUSDT", setup_id="hlm-doge")
    assert out.get("actual_exchange_writes") == 0
    assert out.get("exchange_error", {}).get("ret_code") == 10001
    assert classify_entry_submit(submit_out=out, adopt_existing_long=False, skip_entry=False) == "DEFINITIVELY_REJECTED"


def test_executor_success_exchange_accepted(monkeypatch):
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setattr(
        "research_charts.hlm_live_real_execution_v1._wait_for_order_terminal",
        lambda *a, **k: {"ok": True, "order_status": "New", "order_id": "oid-1"},
    )
    link = setup_order_link_id("hlm-doge", "entry")
    prep = {"ok": True, "order_link_id": link, "body": {"side": "Buy", "qty": "1", "orderType": "Limit", "price": "1", "timeInForce": "GTC", "positionIdx": 1}}
    om = _FakeOM(result={"result": {"orderId": "oid-1"}})
    ex = HlmLiveRealExecutor(order_manager=om)
    out = ex.submit_prepared_order(prep, symbol="DOGEUSDT", setup_id="hlm-doge")
    assert out.get("actual_exchange_writes") == 1
    assert "GTC" in om.last_payload_json


def test_sim_setup_completed_does_not_complete_real(monkeypatch, tmp_path):
    monkeypatch.setenv("HLM_SIM_USER_DATA_DIR", str(tmp_path))
    from decimal import Decimal

    from research_charts.hlm_exit_phase_v1 import persist_initial_long_tp

    persist_initial_long_tp(
        hedge_setup_id="hlm-dogeusdt-baee881d", symbol="DOGEUSDT", price=Decimal("0.05612")
    )
    acct = HlmAccountingState(
        hedge_setup_id="hlm-dogeusdt-baee881d",
        symbol="DOGEUSDT",
        original_main_position_qty=0,
        long_qty=0,
        long_avg=None,
        short_qty=0,
        short_avg=None,
        realized_gross_pnl=0,
        fees_paid=0,
        funding_net=0,
        fill_count=0,
        ledger_revision="t",
        data_source="test",
        accounting_status="ok",
    )
    out = reconcile_initial_long_tp_setup_completion(
        symbol="DOGEUSDT",
        setup_id="hlm-dogeusdt-baee881d",
        accounting=acct,
        executor=object(),
        session_doc={"entry_submit_status": "EXCHANGE_ACCEPTED"},
    )
    assert out.get("skipped") == "pending_entry"
    assert out.get("setup_completed") is not True


def test_cancel_scope_preserves_compact_hlm():
    orders = [
        {"orderId": "1", "orderLinkId": setup_order_link_id("hlm-doge", "hedge-open-50")},
        {"orderId": "2", "orderLinkId": "foreign-bot"},
    ]
    to_cancel, preserved = partition_open_orders(orders)
    assert len(preserved) == 1
    assert is_hlm_managed_order_link(orders[0]["orderLinkId"])