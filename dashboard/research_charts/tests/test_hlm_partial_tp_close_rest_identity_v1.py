"""Partial TP must not adopt Close Rest order identity by exchange shape alone."""

from __future__ import annotations

from decimal import Decimal

from research_charts.hlm_hedge_lifecycle_v1 import merge_lifecycle
from research_charts.hlm_live_partial_tp_bind_v1 import bind_partial_tp_after_create
from research_charts.hlm_live_partial_tp_order_resolve_v1 import (
    partial_tp_resolve_rejected_order_ids,
    resolve_new_partial_tp_order,
    resolve_partial_tp_singleton_relaxed,
)
from research_charts.hlm_live_partial_tp_reuse_v1 import archive_filled_partial_tp_for_reuse


def _shape_row(*, oid: str, trig: str, qty: str = "31") -> dict:
    return {
        "orderId": oid,
        "symbol": "DOGEUSDT",
        "side": "Buy",
        "positionIdx": 2,
        "reduceOnly": True,
        "orderStatus": "Untriggered",
        "triggerPrice": trig,
        "qty": qty,
        "orderType": "Market",
    }


def _session_with_close_rest(*, cr_oid: str) -> dict:
    return {
        "order_map": {
            "close_rest_auto_v1": {
                "hedge_action": "hedge_close_rest",
                "chart_kind": "hedge_close_rest_real",
                "order_id": cr_oid,
                "order_link_id": "hlm-cr-link",
            },
            "ll-partial": {
                "hedge_action": "hedge_close_25",
                "exchange_status": "FILLED",
                "prior_order_id": "69320734-partial",
            },
        },
        "hedge_lifecycle_p1hfg": {"close_rest_order_id": cr_oid, "first_tp_done": True},
    }


def test_close_rest_oid_rejected_from_relaxed_singleton():
    cr = "6c56bff7-close-rest"
    session = _session_with_close_rest(cr_oid=cr)
    open_orders = [_shape_row(oid=cr, trig="0.04811")]
    out = resolve_partial_tp_singleton_relaxed(
        symbol="DOGEUSDT",
        open_orders_after=open_orders,
        expected_qty=Decimal("31"),
        session_doc=session,
    )
    assert out.get("ok") is False
    assert out.get("reason") == "partial_tp_order_not_found"


def test_new_partial_tp_binds_when_not_close_rest_owned():
    cr = "6c56bff7-close-rest"
    partial = "new-partial-after-rehedge"
    session = _session_with_close_rest(cr_oid=cr)
    rows = [
        _shape_row(oid=cr, trig="0.04811"),
        _shape_row(oid=partial, trig="0.04759"),
    ]
    out = resolve_partial_tp_singleton_relaxed(
        symbol="DOGEUSDT",
        open_orders_after=rows,
        expected_qty=Decimal("31"),
        session_doc=session,
    )
    assert out.get("ok") is True
    assert out["order_id"] == partial


def test_strict_resolve_ignores_close_rest_singleton():
    cr = "6c56bff7-close-rest"
    session = _session_with_close_rest(cr_oid=cr)
    after = [_shape_row(oid=cr, trig="0.04759")]
    out = resolve_new_partial_tp_order(
        symbol="DOGEUSDT",
        open_orders_before=[],
        open_orders_after=after,
        expected_qty=Decimal("31"),
        expected_trigger=Decimal("0.04759"),
        session_doc=session,
    )
    assert out.get("ok") is False


def test_bind_after_create_does_not_pick_close_rest(monkeypatch):
    cr = "6c56bff7-close-rest"
    session = _session_with_close_rest(cr_oid=cr)
    session["order_map"]["ll-partial"] = {
        "hedge_action": "hedge_close_25",
        "partial_tp_qty": "31",
    }
    row = _shape_row(oid=cr, trig="0.04759")

    class _OM:
        def fetch_open_orders(self, symbol, category="linear"):
            return [row]

    ex = type("Ex", (), {"_om_or_load": lambda self: _OM()})()
    monkeypatch.setattr("research_charts.hlm_live_partial_tp_bind_v1.time.sleep", lambda _s: None)

    out = bind_partial_tp_after_create(
        session_doc=session,
        preview=None,
        live_line_ref="ll-partial",
        line={"trigger_price": "0.04759"},
        expected_qty=Decimal("31"),
        expected_trigger=Decimal("0.04759"),
        executor=ex,
        symbol="DOGEUSDT",
        open_orders_before=[],
    )
    assert out.get("bound") is False or out.get("ok") is False


def test_archive_dedupes_partial_tp_fill_history_by_order_id():
    oid = "69320734-partial"
    session = {
        "order_map": {
            "ll-partial": {
                "hedge_action": "hedge_close_25",
                "order_id": oid,
                "partial_tp_qty": "31",
            }
        },
        "partial_tp_fill_history": [],
    }
    lc = merge_lifecycle(session)
    arch1 = archive_filled_partial_tp_for_reuse(session_doc=session, lifecycle=dict(lc))
    assert arch1["archived"] == 1
    assert len(session["partial_tp_fill_history"]) == 1
    session["order_map"]["ll-partial"]["order_id"] = oid
    lc2 = merge_lifecycle(session)
    arch2 = archive_filled_partial_tp_for_reuse(session_doc=session, lifecycle=dict(lc2))
    assert arch2["archived"] == 0
    assert len(session["partial_tp_fill_history"]) == 1


def test_rejected_ids_from_lifecycle_and_order_map():
    cr = "6c56bff7-close-rest"
    session = _session_with_close_rest(cr_oid=cr)
    ids = partial_tp_resolve_rejected_order_ids(session)
    assert cr in ids