"""tg20 — Close Rest deferred trigger crossing then single submit."""

from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from research_charts.hlm_hedge_lifecycle_v1 import (
    CLOSE_REST_ACTIVE,
    CLOSE_REST_TRIGGER_ALREADY_CROSSED,
    TP_FILLED,
    merge_lifecycle,
)
from research_charts.hlm_live_close_rest_execution_v1 import process_automatic_close_rest_v1
from research_charts.hlm_live_close_rest_gate_v1 import CLOSE_REST_AUTO_LINE_REF
from research_charts.hlm_live_close_rest_trigger_v1 import initial_close_rest_trigger
from research_charts.hlm_position_authority_integration_v1 import (
    accounting_hint_from_values,
    apply_authoritative_position_authority_to_session,
    update_position_authority_from_reconcile,
)
from research_charts.hlm_position_authority_v1 import clear_position_authority_store
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation

_SYM = "DOGEUSDT"
_LIVE = "hlm-dogeusdt-baee881d-live"
_ENTRY = Decimal("0.04768")


@pytest.fixture
def env(tmp_path, monkeypatch):
    apply_hlm_test_isolation(monkeypatch, tmp_path / "iso")
    clear_position_authority_store()
    monkeypatch.setenv("HLM_CLOSE_REST_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    yield
    clear_position_authority_store()


def _tg20_session() -> dict:
    preview = {
        "strategy": {
            "close_rest_offset_pct": "-0.5",
            "close_rest_offset_pct_semantics": "signed_v2",
        }
    }
    trig = initial_close_rest_trigger(
        symbol=_SYM,
        confirmed_hedge_entry_price=_ENTRY,
        strategy=preview["strategy"],
    )
    assert trig == "0.04744"
    return {
        "symbol": _SYM,
        "live_setup_id": _LIVE,
        "trade_generation": 20,
        "real_session_active": True,
        "open_orders_snapshot_ok": True,
        "hedge_close_25_fill_confirmed": True,
        "hedge_lifecycle_p1hfg": {
            **merge_lifecycle({}),
            "first_tp_done": True,
            "tp_ack": True,
            "tp_state": TP_FILLED,
            "hedge_state": "HEDGE_FILLED",
            "hedge_order_id": "c2d068f5-8665-4c80-b0ff-882c93f088d0",
            "confirmed_hedge_entry_price": format(_ENTRY, "f"),
            "confirmed_hedge_entry_order_id": "c2d068f5-8665-4c80-b0ff-882c93f088d0",
            "confirmed_hedge_entry_price_source": "rest_execution_vwap",
            "confirmed_hedge_entry_final": True,
            "confirmed_hedge_entry_trade_generation": 20,
            "confirmed_hedge_entry_live_setup_id": _LIVE,
        },
        "_preview": preview,
    }


def _pa_short_125(session: dict) -> None:
    acct = accounting_hint_from_values(long_qty=Decimal("500"), short_qty=Decimal("125"))
    _, bundle = update_position_authority_from_reconcile(
        symbol=_SYM,
        live_setup_id=_LIVE,
        trade_generation=20,
        reconcile={
            "ok": True,
            "positions": [
                {"symbol": _SYM, "positionIdx": 1, "size": "500", "avgPrice": "0.04768", "side": "Buy"},
                {"symbol": _SYM, "positionIdx": 2, "size": "125", "avgPrice": "0.04768", "side": "Sell"},
            ],
            "positions_read": {"ok": True},
        },
        accounting=acct,
    )
    apply_authoritative_position_authority_to_session(session, bundle, accounting=acct)


def test_tg20_close_rest_submits_without_market_ticker_defer(env):
    session = _tg20_session()
    preview = session.pop("_preview")
    _pa_short_125(session)
    acc = SimpleNamespace(long_qty=Decimal("500"), short_qty=Decimal("250"))
    submits: list[dict] = []

    def _submit(prep: dict) -> dict:
        submits.append(prep)
        return {
            "ok": True,
            "actual_exchange_writes": 1,
            "confirm": {"conditional_confirmed": True, "order_id": "cr-tg20-1"},
            "order_id": "cr-tg20-1",
        }

    first = process_automatic_close_rest_v1(
        symbol=_SYM,
        live_setup_id=_LIVE,
        session_doc=session,
        accounting=acc,
        executor=None,
        submit_close_rest_fn=_submit,
        partial_tp_fill_confirmed=True,
        last_price=Decimal("0.04767"),
        preview=preview,
    )
    assert first.get("deferred") is not True
    assert len(submits) == 1
    dup = process_automatic_close_rest_v1(
        symbol=_SYM,
        live_setup_id=_LIVE,
        session_doc=session,
        accounting=acc,
        executor=None,
        submit_close_rest_fn=_submit,
        partial_tp_fill_confirmed=True,
        last_price=Decimal("0.04767"),
        preview=preview,
    )
    assert dup.get("reason") in ("close_rest_already_handled", "close_rest_already_bound", "close_rest_submitting")
    assert len(submits) == 1

    om = MagicMock()
    om.fetch_open_orders.return_value = [
        {
            "orderId": "cr-tg20-1",
            "side": "Buy",
            "positionIdx": 2,
            "reduceOnly": True,
            "qty": "125",
            "triggerPrice": "0.04744",
        }
    ]

    class _Exec:
        def _om_or_load(self):
            return om

    active_out = process_automatic_close_rest_v1(
        symbol=_SYM,
        live_setup_id=_LIVE,
        session_doc=session,
        accounting=acc,
        executor=_Exec(),
        submit_close_rest_fn=_submit,
        partial_tp_fill_confirmed=True,
        last_price=Decimal("0.04743"),
        preview=preview,
    )
    assert active_out.get("skipped") is not False or active_out.get("reason") in (
        "close_rest_already_handled",
        "close_rest_already_bound",
    )
    assert len(submits) == 1
    body = submits[0]["body"]
    assert body["side"] == "Buy"
    assert int(body["positionIdx"]) == 2
    assert int(body["triggerDirection"]) == 1
    assert body["reduceOnly"] is True
    assert body["qty"] == "125"
    assert body["triggerPrice"] == "0.04744"
    lc = session["hedge_lifecycle_p1hfg"]
    assert lc.get("close_rest_state") == CLOSE_REST_ACTIVE
  # duplicate prevention after bind
    session.setdefault("order_map", {})[CLOSE_REST_AUTO_LINE_REF] = {"order_id": "cr-tg20-1"}
    third = process_automatic_close_rest_v1(
        symbol=_SYM,
        live_setup_id=_LIVE,
        session_doc=session,
        accounting=acc,
        executor=_Exec(),
        submit_close_rest_fn=_submit,
        partial_tp_fill_confirmed=True,
        last_price=Decimal("0.04743"),
        preview=preview,
    )
    assert third.get("reason") in ("close_rest_already_handled", "close_rest_already_bound")
    assert len(submits) == 1


def test_flat_short_aborts_deferred(env):
    session = _tg20_session()
    preview = session.pop("_preview")
    session["hedge_lifecycle_p1hfg"]["close_rest_state"] = CLOSE_REST_TRIGGER_ALREADY_CROSSED
    acc = SimpleNamespace(long_qty=Decimal("500"), short_qty=Decimal("0"))
    out = process_automatic_close_rest_v1(
        symbol=_SYM,
        live_setup_id=_LIVE,
        session_doc=session,
        accounting=acc,
        executor=None,
        submit_close_rest_fn=MagicMock(),
        partial_tp_fill_confirmed=True,
        last_price=Decimal("0.04743"),
        preview=preview,
    )
    assert out.get("reason") == "no_remaining_short_leg"
    assert "close_rest_state" not in session["hedge_lifecycle_p1hfg"] or session["hedge_lifecycle_p1hfg"].get(
        "close_rest_state"
    ) != CLOSE_REST_TRIGGER_ALREADY_CROSSED


def test_obsolete_generation_aborts_deferred(env):
    session = _tg20_session()
    preview = session.pop("_preview")
    session["hedge_lifecycle_p1hfg"]["close_rest_state"] = CLOSE_REST_TRIGGER_ALREADY_CROSSED
    session["trade_generation"] = 21
    _pa_short_125(session)
    acc = SimpleNamespace(long_qty=Decimal("500"), short_qty=Decimal("125"))
    out = process_automatic_close_rest_v1(
        symbol=_SYM,
        live_setup_id=_LIVE,
        session_doc=session,
        accounting=acc,
        executor=None,
        submit_close_rest_fn=MagicMock(),
        partial_tp_fill_confirmed=True,
        last_price=Decimal("0.04743"),
        preview=preview,
    )
    assert out.get("reason") == "close_rest_deferred_obsolete_generation"