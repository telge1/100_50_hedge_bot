"""Hedge Open REST execution VWAP reference for Close Rest."""

from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock

from research_charts.hlm_hedge_lifecycle_v1 import HEDGE_FILLED, merge_lifecycle
from research_charts.hlm_live_close_rest_hedge_fill_ref_v1 import (
    CONFIRMED_HEDGE_FILL_SOURCE,
    clear_confirmed_hedge_entry_reference,
    dedupe_execution_rows,
    execution_qty_sum,
    fetch_hedge_open_fill_vwap_from_rest,
    invalidate_confirmed_hedge_fill_if_cycle_changed,
    try_persist_confirmed_hedge_open_fill_vwap,
    vwap_price_from_executions,
)

_SYM = "DOGEUSDT"
_SID = "hlm-test-live"


def _filled_lifecycle(*, oid: str = "oid-1", target: str = "250") -> dict:
    return {
        **merge_lifecycle({}),
        "hedge_state": HEDGE_FILLED,
        "hedge_order_id": oid,
        "hedge_target_qty": target,
        "hedge_cum_filled_qty": target,
    }


def _session(*, trade_gen: int = 1) -> dict:
    return {"symbol": _SYM, "live_setup_id": _SID, "trade_generation": trade_gen, "order_map": {}}


class _Ex:
    def __init__(self, om):
        self._om = om

    def _om_or_load(self):
        return self._om


def _exec_row(*, exec_id: str, qty: str, price: str, oid: str = "oid-1", symbol: str = _SYM) -> dict:
    return {
        "execId": exec_id,
        "orderId": oid,
        "symbol": symbol,
        "execQty": qty,
        "execPrice": price,
        "execType": "Trade",
    }


def test_vwap_weighted_average_multiple_partial_executions():
    rows = [
        {"execQty": "100", "execPrice": "0.04780"},
        {"execQty": "150", "execPrice": "0.04790"},
    ]
    px = vwap_price_from_executions(rows)
    assert px is not None
    expected = (Decimal("100") * Decimal("0.04780") + Decimal("150") * Decimal("0.04790")) / Decimal("250")
    assert abs(px - expected) < Decimal("0.0000001")


def test_duplicate_exec_id_suppressed():
    rows = [
        _exec_row(exec_id="e1", qty="100", price="0.05"),
        _exec_row(exec_id="e1", qty="100", price="0.06"),
        _exec_row(exec_id="e2", qty="150", price="0.05"),
    ]
    deduped, suppressed = dedupe_execution_rows(rows, symbol=_SYM, order_id="oid-1")
    assert suppressed == 1
    assert execution_qty_sum(deduped) == Decimal("250")


def test_incorrect_order_id_and_symbol_excluded():
    rows = [
        _exec_row(exec_id="e1", qty="100", price="0.05", oid="oid-1"),
        _exec_row(exec_id="e2", qty="200", price="0.05", oid="oid-2"),
        _exec_row(exec_id="e3", qty="50", price="0.05", oid="oid-1", symbol="BTCUSDT"),
    ]
    deduped, _ = dedupe_execution_rows(rows, symbol=_SYM, order_id="oid-1")
    assert execution_qty_sum(deduped) == Decimal("100")


def test_fetch_vwap_by_order_id_uses_order_scoped_rest():
    om = MagicMock()
    om.fetch_execution_list_result.return_value = {
        "ok": True,
        "list": [
            _exec_row(exec_id="e1", qty="100", price="0.04780"),
            _exec_row(exec_id="e2", qty="150", price="0.04792"),
        ],
    }
    om.fetch_order_history.return_value = [{"orderStatus": "Filled", "cumExecQty": "250", "qty": "250"}]

    lc = _filled_lifecycle()
    out = fetch_hedge_open_fill_vwap_from_rest(
        _Ex(om),
        symbol=_SYM,
        hedge_order_id="oid-1",
        lifecycle=lc,
        session_doc=_session(),
    )
    assert out["ok"] is True
    assert out["execution_rows"] == 2
    om.fetch_execution_list_result.assert_called()
    call_kw = om.fetch_execution_list_result.call_args.kwargs
    assert call_kw.get("order_id") == "oid-1"
    expected = (Decimal("100") * Decimal("0.04780") + Decimal("150") * Decimal("0.04792")) / Decimal("250")
    assert abs(out["price"] - expected) < Decimal("0.0000001")


def test_incomplete_execution_qty_blocks_final_vwap():
    om = MagicMock()
    om.fetch_execution_list_result.return_value = {
        "ok": True,
        "list": [_exec_row(exec_id="e1", qty="100", price="0.05")],
    }
    lc = _filled_lifecycle(target="250")
    out = fetch_hedge_open_fill_vwap_from_rest(_Ex(om), symbol=_SYM, hedge_order_id="oid-1", lifecycle=lc)
    assert out["ok"] is False
    assert out["error"] == "hedge_open_execution_qty_mismatch"


def test_pagination_collects_all_pages():
    om = MagicMock()
    om.fetch_execution_list_result.side_effect = [
        {
            "ok": True,
            "list": [_exec_row(exec_id="e1", qty="100", price="0.05")],
            "nextPageCursor": "c2",
        },
        {
            "ok": True,
            "list": [_exec_row(exec_id="e2", qty="150", price="0.06")],
        },
    ]
    om.fetch_order_history.return_value = [{"orderStatus": "Filled", "cumExecQty": "250", "qty": "250"}]
    out = fetch_hedge_open_fill_vwap_from_rest(
        _Ex(om),
        symbol=_SYM,
        hedge_order_id="oid-1",
        lifecycle=_filled_lifecycle(),
    )
    assert out["ok"] is True
    assert om.fetch_execution_list_result.call_count == 2


def test_pagination_incomplete_result_blocks():
    om = MagicMock()
    om.fetch_execution_list_result.return_value = {
        "ok": True,
        "list": [_exec_row(exec_id="e1", qty="250", price="0.05")],
        "nextPageCursor": "still-more",
    }
    lc = _filled_lifecycle()
    out = fetch_hedge_open_fill_vwap_from_rest(_Ex(om), symbol=_SYM, hedge_order_id="oid-1", lifecycle=lc)
    assert out["ok"] is False
    assert out["error"] == "hedge_open_execution_history_incomplete"


def test_persist_once_when_final_bindings_match():
    lifecycle = {
        **_filled_lifecycle(),
        "confirmed_hedge_entry_price": "0.04786",
        "confirmed_hedge_entry_order_id": "oid-1",
        "confirmed_hedge_entry_price_source": CONFIRMED_HEDGE_FILL_SOURCE,
        "confirmed_hedge_entry_final": True,
        "confirmed_hedge_entry_trade_generation": 1,
        "confirmed_hedge_entry_live_setup_id": _SID,
    }
    out = try_persist_confirmed_hedge_open_fill_vwap(
        session_doc=_session(),
        lifecycle=lifecycle,
        executor=None,
        symbol=_SYM,
        persist=True,
    )
    assert out.get("skipped_fetch") is True
    assert lifecycle["confirmed_hedge_entry_price"] == "0.04786"


def test_missing_executor_blocker():
    lifecycle = _filled_lifecycle()
    out = try_persist_confirmed_hedge_open_fill_vwap(
        session_doc=_session(),
        lifecycle=lifecycle,
        executor=None,
        symbol=_SYM,
        persist=True,
    )
    assert out["ok"] is False
    assert out.get("error") == "execution_list_unavailable"
    assert "confirmed_hedge_entry_final" not in lifecycle


def test_new_hedge_cycle_invalidates_previous_reference():
    lifecycle = {
        **_filled_lifecycle(oid="oid-2"),
        "confirmed_hedge_entry_price": "0.04",
        "confirmed_hedge_entry_order_id": "oid-1",
        "confirmed_hedge_entry_price_source": CONFIRMED_HEDGE_FILL_SOURCE,
        "confirmed_hedge_entry_final": True,
        "confirmed_hedge_entry_trade_generation": 1,
        "confirmed_hedge_entry_live_setup_id": _SID,
    }
    inv = invalidate_confirmed_hedge_fill_if_cycle_changed(session_doc=_session(), lifecycle=lifecycle)
    assert inv.get("invalidated") is True
    assert lifecycle.get("confirmed_hedge_entry_price") is None


def test_retry_after_incomplete_rest_then_succeed():
    om = MagicMock()
    om.fetch_execution_list_result.side_effect = [
        {"ok": True, "list": [_exec_row(exec_id="e1", qty="100", price="0.05")]},
        {
            "ok": True,
            "list": [
                _exec_row(exec_id="e1", qty="100", price="0.05"),
                _exec_row(exec_id="e2", qty="150", price="0.06"),
            ],
        },
    ]
    om.fetch_order_history.return_value = [{"orderStatus": "Filled", "cumExecQty": "250", "qty": "250"}]
    lc = _filled_lifecycle()
    sess = _session()
    first = try_persist_confirmed_hedge_open_fill_vwap(
        session_doc=sess, lifecycle=lc, executor=_Ex(om), symbol=_SYM, persist=True
    )
    assert first["ok"] is False
    assert first["error"] == "hedge_open_execution_qty_mismatch"
    assert lifecycle_get_final(lc) is False

    second = try_persist_confirmed_hedge_open_fill_vwap(
        session_doc=sess, lifecycle=lc, executor=_Ex(om), symbol=_SYM, persist=True
    )
    assert second["ok"] is True
    assert lc.get("confirmed_hedge_entry_final") is True
    assert lc.get("confirmed_hedge_entry_order_id") == "oid-1"


def lifecycle_get_final(lc: dict) -> bool:
    return bool(lc.get("confirmed_hedge_entry_final"))


def test_trade_generation_change_clears_confirmed_reference():
    lifecycle = {
        **_filled_lifecycle(),
        "confirmed_hedge_entry_price": "0.05",
        "confirmed_hedge_entry_order_id": "oid-1",
        "confirmed_hedge_entry_price_source": CONFIRMED_HEDGE_FILL_SOURCE,
        "confirmed_hedge_entry_final": True,
        "confirmed_hedge_entry_trade_generation": 1,
        "confirmed_hedge_entry_live_setup_id": _SID,
    }
    invalidate_confirmed_hedge_fill_if_cycle_changed(session_doc=_session(trade_gen=2), lifecycle=lifecycle)
    assert "confirmed_hedge_entry_price" not in lifecycle