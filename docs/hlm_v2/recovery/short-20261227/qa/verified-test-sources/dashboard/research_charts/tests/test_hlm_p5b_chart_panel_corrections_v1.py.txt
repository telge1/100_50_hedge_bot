"""P5B targeted chart authority, pre-submit preview, and state projections."""

from __future__ import annotations

import pytest

from research_charts.hlm_hedge_lifecycle_v1 import (
    REHEDGE_ACTIVE,
    REHEDGE_SUBMITTING,
    TP_ACTIVE,
    TP_SUBMITTING,
)
from research_charts.hlm_live_preview_strategy_editable_v1 import (
    build_preview_strategy_editable_payload,
    partial_tp_preview_strategy_editable,
    rehedge_preview_strategy_editable,
)
from research_charts.hlm_live_real_exit_status_v1 import (
    build_initial_long_tp_chart_binding,
    project_initial_long_tp_chart_for_real_state,
)


def test_project_initial_long_tp_chart_includes_session_identity():
    session = {
        "real_session_active": True,
        "trade_generation": 17,
        "dynamic_exits_armed": False,
        "exit_legs": {"long_tp": {"confirmation_status": "exchange_confirmed", "exit_phase_owner": "initial"}},
    }
    bind = project_initial_long_tp_chart_for_real_state(
        session,
        symbol="DOGEUSDT",
        live_setup_id="hlm-dogeusdt-test-live",
    )
    assert bind.get("blue_line_exchange_draggable") is True
    assert bind.get("symbol") == "DOGEUSDT"
    assert bind.get("live_setup_id") == "hlm-dogeusdt-test-live"
    assert bind.get("trade_generation") == 17


def test_rehedge_editable_only_planned_phase():
    doc = {"real_session_active": True, "hedge_lifecycle_p1hfg": {}, "order_map": {}}
    assert rehedge_preview_strategy_editable(doc) is True
    doc["hedge_lifecycle_p1hfg"] = {"rehedge_state": REHEDGE_SUBMITTING}
    assert rehedge_preview_strategy_editable(doc) is False
    doc["hedge_lifecycle_p1hfg"] = {"rehedge_state": REHEDGE_ACTIVE}
    assert rehedge_preview_strategy_editable(doc) is False
    doc["hedge_lifecycle_p1hfg"] = {}
    doc["order_map"] = {"rh": {"hedge_action": "re_hedge_50", "order_id": "oid-1"}}
    assert rehedge_preview_strategy_editable(doc) is False


def test_partial_tp_editable_blocks_submitting_and_bound():
    doc = {"real_session_active": True, "hedge_lifecycle_p1hfg": {}, "order_map": {}}
    assert partial_tp_preview_strategy_editable(doc) is True
    doc["hedge_lifecycle_p1hfg"] = {"tp_state": TP_SUBMITTING}
    assert partial_tp_preview_strategy_editable(doc) is False
    doc["hedge_lifecycle_p1hfg"] = {"tp_state": TP_ACTIVE}
    assert partial_tp_preview_strategy_editable(doc) is False
    doc["hedge_lifecycle_p1hfg"] = {}
    doc["order_map"] = {"tp": {"hedge_action": "hedge_close_25", "order_id": "tp-1"}}
    assert partial_tp_preview_strategy_editable(doc) is False


def test_dynamic_be_retires_initial_tp_draggable():
    session = {
        "real_session_active": True,
        "dynamic_exits_armed": True,
        "exit_legs": {"long_tp": {"exit_phase_owner": "initial"}},
    }
    bind = build_initial_long_tp_chart_binding(session)
    assert bind.get("blue_line_exchange_draggable") is False


def test_live_real_state_light_projects_initial_long_tp_chart(monkeypatch):
    from research_charts.hlm_live_service_v1 import live_real_state

    monkeypatch.setenv("HLM_LIVE_PREVIEW_ENABLED", "1")
    calls: list[tuple] = []

    def _fake_project(session, **kw):
        calls.append((session.get("trade_generation"), kw.get("symbol")))
        return {
            "blue_line_exchange_draggable": True,
            "symbol": kw.get("symbol"),
            "live_setup_id": kw.get("live_setup_id"),
            "trade_generation": session.get("trade_generation"),
        }

    def _fake_editable(doc, preview, **kw):
        return {
            "symbol": kw.get("symbol"),
            "live_setup_id": kw.get("live_setup_id"),
            "trade_generation": doc.get("trade_generation"),
            "re_hedge_50": True,
            "hedge_close_25": True,
        }

    monkeypatch.setattr(
        "research_charts.hlm_live_real_exit_status_v1.project_initial_long_tp_chart_for_real_state",
        _fake_project,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_preview_strategy_editable_v1.build_preview_strategy_editable_payload",
        _fake_editable,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_real_store_v1.load_real_session",
        lambda sym, sid, root=None: {
            "symbol": sym,
            "live_setup_id": sid,
            "real_session_active": True,
            "trade_generation": 3,
            "order_map": {},
            "hedge_lifecycle_p1hfg": {},
        },
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_real_session_v1.real_session_active",
        lambda sym, sid: True,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_store_v1.load_preview",
        lambda sym, sid, root=None: {"symbol": sym, "live_setup_id": sid, "action_lines": []},
    )

    body = live_real_state({"symbol": "DOGEUSDT", "live_setup_id": "hlm-dogeusdt-x-live", "ui_poll": True})
    assert body.get("initial_long_tp_chart", {}).get("blue_line_exchange_draggable") is True
    assert body.get("preview_strategy_editable", {}).get("re_hedge_50") is True
    assert calls and calls[0][0] == 3


def test_assert_preview_strategy_editable_raises_when_locked():
    from research_charts.hlm_hedge_schema_v1 import HlmHedgeValidationError
    from research_charts.hlm_live_preview_strategy_editable_v1 import (
        assert_preview_strategy_editable_for_drag,
    )

    doc = {
        "real_session_active": True,
        "hedge_lifecycle_p1hfg": {"rehedge_state": REHEDGE_SUBMITTING},
        "order_map": {},
    }
    with pytest.raises(HlmHedgeValidationError, match="rehedge_preview_locked"):
        assert_preview_strategy_editable_for_drag(doc, {}, hedge_action="re_hedge_50")
    doc2 = {
        "real_session_active": True,
        "hedge_lifecycle_p1hfg": {"tp_state": TP_SUBMITTING},
        "order_map": {},
    }
    with pytest.raises(HlmHedgeValidationError, match="partial_tp_preview_locked"):
        assert_preview_strategy_editable_for_drag(doc2, {}, hedge_action="hedge_close_25")