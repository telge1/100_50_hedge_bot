"""TG40-A: SHORT SL must not chart-bind to archived partial-TP order_map row."""

from __future__ import annotations

from decimal import Decimal

from research_charts.hlm_live_chart_binding_candidate_v1 import (
    is_archived_partial_tp_order_map_row,
    resolve_chart_binding_candidate,
)
from research_charts.hlm_live_partial_tp_bind_v1 import _apply_partial_tp_bind
from research_charts.hlm_live_partial_tp_order_resolve_v1 import (
    partial_tp_resolve_rejected_order_ids,
    resolve_new_partial_tp_order,
)
from research_charts.hlm_worker_ownership_v1 import classify_event_ownership, find_session_order_id_bindings

_ARCHIVED_REF = "ll-c40301ecd019"
_ACTIVE_REF = "ll-new-partial-after-rehedge"
_SHORT_SL_OID = "1b081ea8-short-sl"


def _archived_session(*, short_sl_oid: str = _SHORT_SL_OID) -> dict:
    return {
        "symbol": "DOGEUSDT",
        "live_setup_id": "hlm-dogeusdt-tg40",
        "entry_order_link_generation": 1,
        "order_map": {
            _ARCHIVED_REF: {
                "hedge_action": "hedge_close_25",
                "chart_kind": "hedge_close_partial_tp",
                "exchange_status": "FILLED",
                "prior_order_id": "69320734-partial",
                "partial_tp_qty": "25",
            },
            _ACTIVE_REF: {
                "hedge_action": "hedge_close_25",
                "partial_tp_qty": "31",
            },
        },
        "exit_legs": {
            "short_sl": {
                "leg": "short_sl",
                "order_id": short_sl_oid,
                "native_order_bound": True,
            },
        },
        "hedge_lifecycle_p1hfg": {"first_tp_done": True},
    }


def _preview(*, include_archived_drawing: bool = True) -> dict:
    lines = []
    if include_archived_drawing:
        lines.append(
            {
                "hedge_action": "hedge_close_25",
                "live_line_ref": _ARCHIVED_REF,
                "trigger_price_exchange": "0.04850",
                "sim_drawing_id": "d-archived-partial",
            }
        )
    lines.append(
        {
            "hedge_action": "hedge_close_25",
            "live_line_ref": _ACTIVE_REF,
            "trigger_price_exchange": "0.04759",
            "sim_drawing_id": "d-active-partial",
        }
    )
    return {"action_lines": lines}


def _shape_row(*, oid: str, trig: str, qty: str = "125") -> dict:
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


def test_archived_partial_tp_row_detected():
    row = _archived_session()["order_map"][_ARCHIVED_REF]
    assert is_archived_partial_tp_order_map_row(row) is True
    assert is_archived_partial_tp_order_map_row(_archived_session()["order_map"][_ACTIVE_REF]) is False


def test_chart_candidate_skips_archived_partial_tp_line():
    session = _archived_session()
    preview = _preview()
    ref, line = resolve_chart_binding_candidate(
        session,
        preview,
        bind_kind="partial_tp",
        live_line_ref_hint=_ARCHIVED_REF,
    )
    assert ref == _ACTIVE_REF
    assert line is not None
    assert line["live_line_ref"] == _ACTIVE_REF


def test_native_exit_bind_kind_never_returns_partial_tp_line():
    session = _archived_session()
    preview = _preview()
    ref, line = resolve_chart_binding_candidate(session, preview, bind_kind="native_exit", leg="short_sl")
    assert ref is None and line is None


def test_short_sl_oid_rejected_from_partial_tp_resolve():
    session = _archived_session()
    rejected = partial_tp_resolve_rejected_order_ids(session)
    assert _SHORT_SL_OID in rejected


def test_partial_tp_resolve_ignores_short_sl_exchange_row():
    session = _archived_session()
    after = [_shape_row(oid=_SHORT_SL_OID, trig="0.04500", qty="125")]
    out = resolve_new_partial_tp_order(
        symbol="DOGEUSDT",
        open_orders_before=[],
        open_orders_after=after,
        expected_qty=Decimal("125"),
        expected_trigger=Decimal("0.04500"),
        session_doc=session,
    )
    assert out.get("ok") is False


def test_apply_bind_does_not_promote_archived_line():
    session = _archived_session()
    preview = _preview()
    archived_line = preview["action_lines"][0]
    out = _apply_partial_tp_bind(
        session_doc=session,
        preview=preview,
        live_line_ref=_ARCHIVED_REF,
        line=dict(archived_line),
        resolved={
            "ok": True,
            "order_id": _SHORT_SL_OID,
            "trigger_price": "0.04500",
            "order_link_id": "x",
        },
        workspace=None,
    )
    assert out.get("bound") is False
    assert out.get("reason") == "order_id_not_partial_tp"
    assert session["order_map"][_ARCHIVED_REF].get("order_id") in (None, "")
    assert session["order_map"][_ACTIVE_REF].get("order_id") in (None, "")


def test_single_ownership_binding_when_only_exit_leg_holds_oid():
    session = _archived_session()
    bindings = find_session_order_id_bindings(session, _SHORT_SL_OID)
    assert len(bindings) == 1
    assert bindings[0]["source"] == "exit_legs.short_sl"


def test_duplicate_binding_quarantine_when_archived_row_poisoned():
    session = _archived_session()
    session["order_map"][_ARCHIVED_REF]["order_id"] = _SHORT_SL_OID
    bindings = find_session_order_id_bindings(session, _SHORT_SL_OID)
    assert len(bindings) == 2
    owner = classify_event_ownership(
        session_doc=session,
        active_setups={"DOGEUSDT": str(session["live_setup_id"])},
        symbol="DOGEUSDT",
        order_id=_SHORT_SL_OID,
        order_link_id="",
        position_idx=2,
        side="Buy",
    )
    assert owner.get("ownership") == "quarantine"
    assert owner.get("reason") == "ambiguous_order_id_binding"