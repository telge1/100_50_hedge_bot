"""UI-1C — initial LONG TP chart binding projection and live_drag REAL completion."""

from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from research_charts.hlm_live_real_exit_status_v1 import (
    enrich_real_exit_status_fields,
    map_initial_long_tp_cancel_replace_plan,
    project_initial_long_tp_chart_for_real_state,
)
from research_charts.hlm_live_service_v1 import live_drag

_SYM = "DOGEUSDT"
_LIVE = "hlm-dogeusdt-ui1c-live"
_SETUP = "hlm-dogeusdt-ui1c"
_DRAW = "sim-initial-long-tp-ui1c"
_TP = "0.07000"


def _session(*, dynamic: bool = False, hedge_bound: bool = False) -> dict:
    doc = {
        "real_session_active": True,
        "trade_generation": 9,
        "dynamic_exits_armed": dynamic,
        "exit_legs": {
            "long_tp": {
                "exchange_confirmed_price": _TP,
                "confirmed_price": _TP,
                "confirmation_status": "exchange_confirmed",
                "exit_phase_owner": "dynamic" if dynamic else "initial",
                "requested_normalized_price": _TP,
            }
        },
    }
    if hedge_bound:
        doc["order_map"] = {"ho": {"hedge_action": "hedge_open_50", "order_id": "hedge-oid-1"}}
    return doc


def _preview_with_binding() -> dict:
    return {
        "symbol": _SYM,
        "live_setup_id": _LIVE,
        "revision": 4,
        "strategy": {"initial_long_tp_price": _TP, "exit_phase": "initial"},
        "chart_line_unified": {
            "hedge_action": "initial_long_tp",
            "drawing_id": _DRAW,
            "trigger_price_exchange": _TP,
        },
    }


def test_project_uses_preview_chart_line_when_workspace_missing():
    bind = project_initial_long_tp_chart_for_real_state(
        _session(),
        symbol=_SYM,
        live_setup_id=_LIVE,
        workspace_session=None,
        preview=_preview_with_binding(),
    )
    assert bind.get("authoritative_sim_drawing_id") == _DRAW
    assert bind.get("authoritative_sim_drawing_id_source") == "preview_chart_line_unified"
    assert bind.get("blue_line_exchange_draggable") is True


def test_enrich_real_status_loads_preview_for_initial_long_tp_chart(monkeypatch):
    preview = _preview_with_binding()

    monkeypatch.setattr(
        "research_charts.hlm_live_store_v1.load_preview",
        lambda sym, sid, root=None: preview,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_store_v1.resolve_live_preview_dir",
        lambda: "/tmp/preview",
    )
    out = enrich_real_exit_status_fields(
        {},
        symbol=_SYM,
        setup_id=_SETUP,
        session=_session(),
    )
    chart = out.get("initial_long_tp_chart") or {}
    assert chart.get("authoritative_sim_drawing_id") == _DRAW


def test_dynamic_be_retires_draggable_and_skips_preview_binding():
    bind = project_initial_long_tp_chart_for_real_state(
        _session(dynamic=True),
        symbol=_SYM,
        live_setup_id=_LIVE,
        workspace_session=None,
        preview=_preview_with_binding(),
    )
    assert bind.get("blue_line_exchange_draggable") is False
    assert "authoritative_sim_drawing_id" not in bind


def test_hedge_bound_still_projects_draggable_initial_tp():
    bind = project_initial_long_tp_chart_for_real_state(
        _session(hedge_bound=True),
        symbol=_SYM,
        live_setup_id=_LIVE,
        workspace_session=None,
        preview=_preview_with_binding(),
    )
    assert bind.get("blue_line_exchange_draggable") is True
    assert bind.get("authoritative_sim_drawing_id") == _DRAW


def test_map_initial_long_tp_cancel_replace_plan_semantics():
    cr = map_initial_long_tp_cancel_replace_plan(
        {
            "ok": True,
            "actual_exchange_writes": 1,
            "initial_long_tp_operator": {
                "ok": True,
                "actual_exchange_writes": 1,
                "adapter": "initial_long_tp_operator",
            },
        }
    )
    assert cr.get("ok") is True
    assert cr.get("adapter") == "initial_long_tp_operator"
    assert cr.get("actual_exchange_writes") == 1
    assert cr.get("initial_long_tp_operator", {}).get("ok") is True


def test_live_drag_maps_real_cancel_replace_without_hedge_line_cr(monkeypatch):
    preview = _preview_with_binding()
    operator_out = {
        "ok": True,
        "actual_exchange_writes": 1,
        "adapter": "initial_long_tp_operator",
    }
    drag_out = {
        "ok": True,
        "preview": preview,
        "chart_line_unified": preview["chart_line_unified"],
        "cancel_replace_plan": {
            "ok": True,
            "actual_exchange_writes": 1,
            "initial_long_tp_operator": operator_out,
        },
        "updated_line": {},
    }

    fake_sess = MagicMock()
    fake_sess.execute_hedge_line_cr = MagicMock(
        side_effect=AssertionError("execute_hedge_line_cr must not run for initial_long_tp")
    )

    monkeypatch.setattr(
        "research_charts.hlm_live_service_v1.preview_drag_update_price",
        lambda session, preview, body, preview_root=None: drag_out,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_service_v1.load_preview",
        lambda sym, sid, root=None: preview,
    )
    monkeypatch.setattr("research_charts.hlm_live_p6_real_gate_v1.real_execution_armed", lambda: True)
    monkeypatch.setattr(
        "research_charts.hlm_live_real_session_v1.real_session_active",
        lambda sym, sid: True,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_real_session_v1.HlmLiveRealSession.open",
        lambda *a, **k: fake_sess,
    )

    out = live_drag(
        SimpleNamespace(),
        {
            "symbol": _SYM,
            "live_setup_id": _LIVE,
            "sim_drawing_id": _DRAW,
            "trigger_price": "0.07100",
            "revision": 4,
        },
    )
    assert out.get("ok") is True
    cr = out.get("real_cancel_replace") or {}
    assert cr.get("ok") is True
    assert cr.get("actual_exchange_writes") == 1
    assert cr.get("initial_long_tp_operator") == operator_out
    fake_sess.execute_hedge_line_cr.assert_not_called()


def test_repeated_amend_map_preserves_requested_and_confirmed_prices():
    tp2 = "0.07200"
    cr = map_initial_long_tp_cancel_replace_plan(
        {
            "ok": True,
            "actual_exchange_writes": 1,
            "initial_long_tp_operator": {
                "ok": True,
                "actual_exchange_writes": 1,
                "requested_price": tp2,
                "confirmed_price": tp2,
            },
        }
    )
    op = cr.get("initial_long_tp_operator") or {}
    assert Decimal(str(op.get("confirmed_price"))) == Decimal(tp2)