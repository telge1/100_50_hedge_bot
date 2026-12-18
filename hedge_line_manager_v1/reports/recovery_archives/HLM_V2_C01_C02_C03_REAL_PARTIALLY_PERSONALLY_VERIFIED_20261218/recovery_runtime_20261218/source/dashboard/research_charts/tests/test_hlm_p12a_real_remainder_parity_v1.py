"""P12A — DL-007 remainder parity: REAL executor + mock book."""

from __future__ import annotations

from decimal import Decimal

import pytest

from research_charts.hlm_exit_remainder_apply_v1 import reconcile_initial_long_tp_setup_completion
from research_charts.hlm_exit_state_v1 import load_exit_state
from research_charts.hlm_live_mock_exchange_adapter_v1 import MockExchangeBook
from research_charts.hlm_live_real_execution_v1 import HlmLiveRealExecutor
from research_charts.hlm_setup_ledger_v1 import HlmAccountingState
from research_charts.tests.test_hlm_p11e_initial_tp_v1 import _prep, p11e_env
from research_charts.hlm_live_service_v1 import live_mock_fill, live_mock_start
from research_charts.hlm_live_mock_session_v1 import open_mock_session


class _BookOrderManager:
    """Mock exchange OM for REAL executor tests — no outbound exchange."""

    def __init__(self, book: MockExchangeBook) -> None:
        self.book = book
        self.calls: list[dict] = []

    def place_market_order(
        self,
        *,
        symbol: str,
        side: str,
        qty: float,
        position_idx: int = 2,
        category: str = "linear",
        order_link_id: str | None = None,
        reduce_only: bool = False,
    ):
        self.calls.append(
            {
                "symbol": symbol,
                "side": side,
                "qty": qty,
                "position_idx": position_idx,
                "reduce_only": reduce_only,
                "order_link_id": order_link_id,
            }
        )
        if reduce_only and side == "Buy" and position_idx == 2:
            self.book._reduce_short(Decimal(str(qty)), self.book.short_avg or Decimal("0.1"))
        return {"orderId": "mock-rem-1"}


def test_dl007_real_executor_closes_short_remainder(monkeypatch):
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    book = MockExchangeBook(symbol="DOGEUSDT", base_setup_id="hlm-dogeusdt-test")
    book.long_qty = Decimal("0")
    book.short_qty = Decimal("50")
    book.short_avg = Decimal("0.09")
    book.orders["h1"] = {
        "order_id": "h1",
        "status": "New",
        "hedge_action": "hedge_close_25",
        "side": "Buy",
    }
    acct = HlmAccountingState(
        hedge_setup_id="hlm-dogeusdt-test",
        symbol="DOGEUSDT",
        original_main_position_qty=Decimal("100"),
        long_qty=Decimal("0"),
        long_avg=None,
        short_qty=Decimal("50"),
        short_avg=Decimal("0.09"),
        realized_gross_pnl=Decimal("0"),
        fees_paid=Decimal("0"),
        funding_net=Decimal("0"),
        fill_count=2,
        ledger_revision="t",
        data_source="test",
        accounting_status="ok",
    )
    from research_charts.hlm_exit_phase_v1 import persist_initial_long_tp
    from research_charts.hlm_exit_state_v1 import delete_exit_state

    delete_exit_state("hlm-dogeusdt-test", symbol="DOGEUSDT")
    persist_initial_long_tp(hedge_setup_id="hlm-dogeusdt-test", symbol="DOGEUSDT", price=Decimal("0.07"))
    executor = HlmLiveRealExecutor(order_manager=_BookOrderManager(book))
    out = reconcile_initial_long_tp_setup_completion(
        symbol="DOGEUSDT",
        setup_id="hlm-dogeusdt-test",
        accounting=acct,
        book=None,
        executor=executor,
        session_doc={"entry_submit_status": "ORDER_CONFIRMED"},
    )
    assert out.get("setup_completed") is True
    assert out["dl007"]["status"] == "ARMED"
    assert book.short_qty == Decimal("0")
    assert len(executor._om.calls) == 1
    assert executor._om.calls[0]["reduce_only"] is True
    assert load_exit_state("hlm-dogeusdt-test", symbol="DOGEUSDT").setup_completed is True


def test_p11e_g_uses_canonical_remainder(p11e_env):
    prep = _prep(p11e_env)
    sid = prep["preview"]["live_setup_id"]
    st = live_mock_start({"symbol": "DOGEUSDT"})
    oid = st["placed_orders"][0]["order_id"]
    live_mock_fill({"symbol": "DOGEUSDT", "order_id": oid, "fill_price": "0.06"})
    hoid = next(
        o["order_id"]
        for o in open_mock_session("DOGEUSDT", sid).book.orders.values()
        if o.get("hedge_action") == "hedge_open_50"
    )
    live_mock_fill({"symbol": "DOGEUSDT", "order_id": hoid, "fill_price": "0.09"})
    out = live_mock_fill({"symbol": "DOGEUSDT", "mock_long_tp_fill": True, "fill_price": "0.07"})
    sess = open_mock_session("DOGEUSDT", sid)
    assert out.get("setup_completed") is True
    assert sess.book.long_qty == Decimal("0")
    assert sess.book.short_qty == Decimal("0")
    st_ex = load_exit_state(sess.base_setup_id, symbol="DOGEUSDT")
    assert st_ex is not None and st_ex.setup_completed is True