"""Close Rest deferred visibility + automatic activation (fake transport, canonical paths)."""

from __future__ import annotations

import json
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from research_charts.hlm_hedge_lifecycle_v1 import (
    CLOSE_REST_ACTIVE,
    CLOSE_REST_SUBMITTING,
    CLOSE_REST_TRIGGER_ALREADY_CROSSED,
    TP_FILLED,
    merge_lifecycle,
)
from research_charts.hlm_hedge_panel_status_v1 import build_close_rest_trading_box_card, build_hedge_panel_status
from research_charts.hlm_live_close_rest_manual_drag_v1 import execute_close_rest_operator_drag_release
from research_charts.hlm_live_close_rest_execution_v1 import process_automatic_close_rest_v1
from research_charts.hlm_live_close_rest_gate_v1 import CLOSE_REST_AUTO_LINE_REF
from research_charts.hlm_live_close_rest_overlay_v1 import build_real_close_rest_overlay
from research_charts.hlm_live_close_rest_projection_v1 import (
    apply_close_rest_projection_to_action_line,
    build_close_rest_visibility,
    enrich_action_lines_close_rest_projection,
)
from research_charts.hlm_live_close_rest_trigger_v1 import initial_close_rest_trigger
from research_charts.hlm_live_price_snapshot_v1 import LivePriceSnapshot
from research_charts.hlm_live_preview_sync_v1 import merge_confirmed_exchange_metadata_on_action_lines
from research_charts.hlm_position_authority_integration_v1 import (
    accounting_hint_from_values,
    apply_authoritative_position_authority_to_session,
    update_position_authority_from_reconcile,
)
from research_charts.hlm_position_authority_v1 import clear_position_authority_store
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation

_SYM = "DOGEUSDT"
_LIVE = "hlm-dogeusdt-visibility-live"
_ENTRY = Decimal("0.04807")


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


def _preview_strategy() -> dict:
    return {
        "strategy": {
            "close_rest_offset_pct": "-0.5",
            "close_rest_offset_pct_semantics": "signed_v2",
        }
    }


def _session() -> dict:
    preview = _preview_strategy()
    trig = initial_close_rest_trigger(
        symbol=_SYM,
        confirmed_hedge_entry_price=_ENTRY,
        strategy=preview["strategy"],
    )
    assert trig == "0.04783"
    return {
        "symbol": _SYM,
        "live_setup_id": _LIVE,
        "trade_generation": 23,
        "real_session_active": True,
        "open_orders_snapshot_ok": True,
        "hedge_close_25_fill_confirmed": True,
        "hedge_lifecycle_p1hfg": {
            **merge_lifecycle({}),
            "first_tp_done": True,
            "tp_ack": True,
            "tp_state": TP_FILLED,
            "hedge_state": "HEDGE_FILLED",
            "hedge_order_id": "hedge-oid-vis",
            "confirmed_hedge_entry_price": format(_ENTRY, "f"),
            "confirmed_hedge_entry_order_id": "hedge-oid-vis",
            "confirmed_hedge_entry_price_source": "rest_execution_vwap",
            "confirmed_hedge_entry_final": True,
            "confirmed_hedge_entry_trade_generation": 23,
            "confirmed_hedge_entry_live_setup_id": _LIVE,
        },
        "_preview": preview,
    }


def _pa_short_125(session: dict) -> SimpleNamespace:
    acct = accounting_hint_from_values(long_qty=Decimal("375"), short_qty=Decimal("125"))
    _, bundle = update_position_authority_from_reconcile(
        symbol=_SYM,
        live_setup_id=_LIVE,
        trade_generation=23,
        reconcile={
            "ok": True,
            "positions": [
                {"symbol": _SYM, "positionIdx": 1, "size": "375", "avgPrice": format(_ENTRY, "f"), "side": "Buy"},
                {"symbol": _SYM, "positionIdx": 2, "size": "125", "avgPrice": format(_ENTRY, "f"), "side": "Sell"},
            ],
            "positions_read": {"ok": True},
        },
        accounting=acct,
    )
    apply_authoritative_position_authority_to_session(session, bundle, accounting=acct)
    return SimpleNamespace(long_qty=Decimal("375"), short_qty=Decimal("125"))


def _submit_capture(submits: list) -> MagicMock:
    def _fn(prep: dict) -> dict:
        submits.append(prep)
        body = prep.get("bybit_body") or prep.get("body") or {}
        return {
            "ok": True,
            "actual_exchange_writes": 1,
            "confirm": {"conditional_confirmed": True, "order_id": "cr-vis-oid-1"},
            "order_id": "cr-vis-oid-1",
            "bybit_body_echo": body,
        }

    return MagicMock(side_effect=_fn)


def test_case_a_deferred_no_writes_panel_and_overlay(env):
    session = _session()
    preview = session.pop("_preview")
    acc = _pa_short_125(session)
    submits: list = []
    out = process_automatic_close_rest_v1(
        symbol=_SYM,
        live_setup_id=_LIVE,
        session_doc=session,
        accounting=acc,
        executor=None,
        submit_close_rest_fn=_submit_capture(submits),
        partial_tp_fill_confirmed=True,
        last_price=Decimal("0.04811"),
        preview=preview,
    )
    assert out.get("deferred") is True
    assert out.get("actual_exchange_writes") == 0
    assert submits == []
    assert session["hedge_lifecycle_p1hfg"]["close_rest_state"] == CLOSE_REST_TRIGGER_ALREADY_CROSSED

    vis = build_close_rest_visibility(session_doc=session, short_qty=acc.short_qty, symbol=_SYM)
    assert vis["phase"] == "deferred"
    assert vis["desired_trigger_price"] == "0.04783"
    assert vis["no_exchange_order"] is True

    panel = build_hedge_panel_status(session_doc=session, long_qty=acc.long_qty, short_qty=acc.short_qty)
    assert panel["primary_key"] == "close_rest_deferred"
    assert panel["close_rest_visibility"]["defer_reason"] == CLOSE_REST_TRIGGER_ALREADY_CROSSED

    ov = build_real_close_rest_overlay(symbol=_SYM, setup_id=_LIVE, session=session)
    assert ov is not None
    assert ov["metadata"]["close_rest_deferred"] is True
    assert ov["style"]["line_style"] == "dashed"
    assert ov["metadata"].get("exchange_order_id") in (None, "")

    lines = enrich_action_lines_close_rest_projection(
        [{"hedge_action": "hedge_close_rest", "live_line_ref": CLOSE_REST_AUTO_LINE_REF, "trigger_direction": "up"}],
        session_doc=session,
        symbol=_SYM,
        short_qty=acc.short_qty,
    )
    assert lines[0].get("close_rest_deferred") is True
    assert lines[0].get("execution_status") == "DRAFT"


def test_case_b_deferred_to_single_submit_payload(env):
    session = _session()
    preview = session.pop("_preview")
    acc = _pa_short_125(session)
    submits: list = []
    submit = _submit_capture(submits)
    process_automatic_close_rest_v1(
        symbol=_SYM,
        live_setup_id=_LIVE,
        session_doc=session,
        accounting=acc,
        executor=None,
        submit_close_rest_fn=submit,
        partial_tp_fill_confirmed=True,
        last_price=Decimal("0.04811"),
        preview=preview,
    )
    active = process_automatic_close_rest_v1(
        symbol=_SYM,
        live_setup_id=_LIVE,
        session_doc=session,
        accounting=acc,
        executor=None,
        submit_close_rest_fn=submit,
        partial_tp_fill_confirmed=True,
        last_price=Decimal("0.04780"),
        preview=preview,
    )
    assert len(submits) == 1
    assert active.get("actual_exchange_writes") == 1
    body = submits[0].get("bybit_body") or submits[0].get("body") or {}
    assert body.get("positionIdx") == 2
    assert int(body.get("triggerDirection")) == 1
    assert body.get("triggerPrice") == "0.04783"
    assert body.get("qty") == "125"
    assert body.get("reduceOnly") is True
    assert body.get("closeOnTrigger") is True
    assert session["hedge_lifecycle_p1hfg"]["close_rest_state"] == CLOSE_REST_ACTIVE

    session["order_map"] = {
        CLOSE_REST_AUTO_LINE_REF: {
            "order_id": "cr-vis-oid-1",
            "confirmed_trigger_price": "0.04783",
            "close_rest_qty": "125",
        }
    }
    ov = build_real_close_rest_overlay(symbol=_SYM, setup_id=_LIVE, session=session)
    assert ov["style"]["line_style"] == "solid"
    assert ov["metadata"]["execution_status"] == "ACTIVE"


def test_case_c_immediate_below_trigger(env):
    session = _session()
    preview = session.pop("_preview")
    acc = _pa_short_125(session)
    submits: list = []
    out = process_automatic_close_rest_v1(
        symbol=_SYM,
        live_setup_id=_LIVE,
        session_doc=session,
        accounting=acc,
        executor=None,
        submit_close_rest_fn=_submit_capture(submits),
        partial_tp_fill_confirmed=True,
        last_price=Decimal("0.04770"),
        preview=preview,
    )
    assert len(submits) == 1
    assert out.get("deferred") is not True
    assert session["hedge_lifecycle_p1hfg"].get("close_rest_state") != CLOSE_REST_TRIGGER_ALREADY_CROSSED


def test_case_d_duplicate_ticks(env):
    session = _session()
    preview = session.pop("_preview")
    acc = _pa_short_125(session)
    submits: list = []
    submit = _submit_capture(submits)
    for _ in range(5):
        process_automatic_close_rest_v1(
            symbol=_SYM,
            live_setup_id=_LIVE,
            session_doc=session,
            accounting=acc,
            executor=None,
            submit_close_rest_fn=submit,
            partial_tp_fill_confirmed=True,
            last_price=Decimal("0.04770"),
            preview=preview,
        )
    assert len(submits) == 1


def test_case_e_missing_last_price_no_submit(env, monkeypatch):
    session = _session()
    preview = session.pop("_preview")
    acc = _pa_short_125(session)
    submits: list = []

    def _empty_price(_sym: str, **kwargs):
        return LivePriceSnapshot(
            symbol=_SYM,
            last_price=None,
            mark_price=None,
            source="test",
            fetched_at=0.0,
            max_age_sec=30.0,
        )

    monkeypatch.setattr(
        "research_charts.hlm_live_close_rest_execution_v1.fetch_live_price_snapshot",
        _empty_price,
    )
    out = process_automatic_close_rest_v1(
        symbol=_SYM,
        live_setup_id=_LIVE,
        session_doc=session,
        accounting=acc,
        executor=None,
        submit_close_rest_fn=_submit_capture(submits),
        partial_tp_fill_confirmed=True,
        last_price=None,
        preview=preview,
    )
    assert submits == []
    assert out.get("reason") == "close_rest_last_price_unavailable"
    assert session["hedge_lifecycle_p1hfg"].get("close_rest_state") != CLOSE_REST_TRIGGER_ALREADY_CROSSED


def test_case_i_terminal_no_active_overlay(env):
    session = _session()
    lc = session["hedge_lifecycle_p1hfg"]
    lc["close_rest_state"] = "CLOSE_REST_FILLED"
    lc["close_rest_done"] = True
    assert build_real_close_rest_overlay(symbol=_SYM, setup_id=_LIVE, session=session) is None

    preview = {"live_setup_id": _LIVE, "action_lines": [{"sim_drawing_id": "sim-cr", "hedge_action": "hedge_close_rest"}]}
    merged = merge_confirmed_exchange_metadata_on_action_lines(
        preview["action_lines"],
        preview=preview,
        symbol=_SYM,
        session_doc=session,
    )
    lines = enrich_action_lines_close_rest_projection(merged, session_doc=session, symbol=_SYM)
    assert lines[0].get("close_rest_terminal") is True


def test_case_j_submitting_with_oid_not_exchange_confirmed_active(env):
    """SUBMITTING + orderId must not project exchange-confirmed ACTIVE (panel, chart, action line)."""
    session = _session()
    lc = session["hedge_lifecycle_p1hfg"]
    lc["close_rest_state"] = CLOSE_REST_SUBMITTING
    lc["close_rest_submitted_trigger"] = "0.04783"
    session["order_map"] = {
        CLOSE_REST_AUTO_LINE_REF: {
            "order_id": "cr-pending-oid",
            "close_rest_qty": "125",
        }
    }
    vis = build_close_rest_visibility(session_doc=session, short_qty=Decimal("125"), symbol=_SYM)
    assert vis["phase"] == "submitting"
    assert vis.get("exchange_confirmed_active") is False

    line = apply_close_rest_projection_to_action_line(
        {"hedge_action": "hedge_close_rest", "live_line_ref": CLOSE_REST_AUTO_LINE_REF},
        vis,
    )
    assert line.get("execution_status") == "REPLACING"
    assert line.get("close_rest_submit_pending") is True
    assert line.get("armed") is False

    panel = build_hedge_panel_status(session_doc=session, long_qty=Decimal("375"), short_qty=Decimal("125"))
    assert panel["exchange_confirmed"]["close_rest_order_ack"] is False

    ov = build_real_close_rest_overlay(symbol=_SYM, setup_id=_LIVE, session=session)
    assert ov is not None
    assert ov["metadata"]["execution_status"] == "PENDING"
    assert ov["metadata"].get("exchange_confirmed_active") is False
    assert ov["style"]["line_style"] == "dotted"


def test_case_k_active_oid_exchange_confirmed_projection(env):
    session = _session()
    lc = session["hedge_lifecycle_p1hfg"]
    lc["close_rest_state"] = CLOSE_REST_ACTIVE
    lc["close_rest_submitted_trigger"] = "0.04783"
    session["order_map"] = {
        CLOSE_REST_AUTO_LINE_REF: {
            "order_id": "cr-active-oid",
            "confirmed_trigger_price": "0.04783",
            "close_rest_qty": "125",
        }
    }
    vis = build_close_rest_visibility(session_doc=session, short_qty=Decimal("125"), symbol=_SYM)
    assert vis["phase"] == "active"
    assert vis.get("exchange_confirmed_active") is True
    line = apply_close_rest_projection_to_action_line(
        {"hedge_action": "hedge_close_rest", "live_line_ref": CLOSE_REST_AUTO_LINE_REF},
        vis,
    )
    assert line.get("execution_status") == "ACTIVE"
    ov = build_real_close_rest_overlay(symbol=_SYM, setup_id=_LIVE, session=session)
    assert ov["metadata"]["execution_status"] == "ACTIVE"
    assert ov["style"]["line_style"] == "solid"


def test_case_f_manual_drag_persists_trigger_worker_does_not_recalc(env):
    session = _session()
    preview = session.pop("_preview")
    acc = _pa_short_125(session)
    submits: list = []
    submit = _submit_capture(submits)
    process_automatic_close_rest_v1(
        symbol=_SYM,
        live_setup_id=_LIVE,
        session_doc=session,
        accounting=acc,
        executor=None,
        submit_close_rest_fn=submit,
        partial_tp_fill_confirmed=True,
        last_price=Decimal("0.04811"),
        preview=preview,
    )
    manual_trig = "0.04790"
    out = execute_close_rest_operator_drag_release(
        symbol=_SYM,
        live_setup_id=_LIVE,
        new_trigger_raw=manual_trig,
        session_doc=session,
        preview=preview,
        accounting=acc,
        executor=None,
        submit_close_rest_fn=submit,
    )
    assert session["hedge_lifecycle_p1hfg"].get("close_rest_manual_trigger") is True
    assert session["hedge_lifecycle_p1hfg"].get("close_rest_submitted_trigger") == manual_trig
    for _ in range(3):
        process_automatic_close_rest_v1(
            symbol=_SYM,
            live_setup_id=_LIVE,
            session_doc=session,
            accounting=acc,
            executor=None,
            submit_close_rest_fn=submit,
            partial_tp_fill_confirmed=True,
            last_price=Decimal("0.04811"),
            preview=preview,
        )
    assert session["hedge_lifecycle_p1hfg"].get("close_rest_submitted_trigger") == manual_trig
    assert session["hedge_lifecycle_p1hfg"].get("close_rest_submitted_trigger") != "0.04783"


def test_case_g_trading_box_card_deferred(env):
    session = _session()
    preview = session.pop("_preview")
    acc = _pa_short_125(session)
    process_automatic_close_rest_v1(
        symbol=_SYM,
        live_setup_id=_LIVE,
        session_doc=session,
        accounting=acc,
        executor=None,
        submit_close_rest_fn=MagicMock(),
        partial_tp_fill_confirmed=True,
        last_price=Decimal("0.04811"),
        preview=preview,
    )
    panel = build_hedge_panel_status(session_doc=session, long_qty=acc.long_qty, short_qty=acc.short_qty)
    box = panel.get("close_rest_trading_box") or build_close_rest_trading_box_card(
        session_doc=session, short_qty=acc.short_qty, symbol=_SYM
    )
    assert box is not None
    assert box.get("visible") is True
    assert "über Trigger" in box.get("status_label_de", "") or "unter Trigger" in box.get("status_label_de", "")
    assert box.get("trigger_price") == "0.04783"
    assert box.get("remaining_qty") == "125"


def test_case_h_deferred_drag_to_valid_submits_one(env, monkeypatch):
    session = _session()
    preview = session.pop("_preview")
    acc = _pa_short_125(session)
    submits: list = []
    submit = _submit_capture(submits)
    process_automatic_close_rest_v1(
        symbol=_SYM,
        live_setup_id=_LIVE,
        session_doc=session,
        accounting=acc,
        executor=None,
        submit_close_rest_fn=submit,
        partial_tp_fill_confirmed=True,
        last_price=Decimal("0.04811"),
        preview=preview,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_close_rest_execution_v1.fetch_live_price_snapshot",
        lambda _sym: LivePriceSnapshot(
            symbol=_SYM,
            last_price=Decimal("0.04780"),
            mark_price=Decimal("0.04780"),
            source="test",
            fetched_at=__import__("time").time(),
            max_age_sec=30.0,
        ),
    )
    out = execute_close_rest_operator_drag_release(
        symbol=_SYM,
        live_setup_id=_LIVE,
        new_trigger_raw="0.04785",
        session_doc=session,
        preview=preview,
        accounting=acc,
        executor=None,
        submit_close_rest_fn=submit,
    )
    assert out.get("ok") or out.get("actual_exchange_writes") == 1
    assert len(submits) == 1