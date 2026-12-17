"""Owned exit hedge chart bindings retire on exchange-terminal fill/cancel."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from research_charts.hlm_hedge_lifecycle_v1 import REHEDGE_ACTIVE, TP_FILLED
from research_charts.hlm_hedge_schema_v1 import EXECUTION_STATUS_ACTIVE, EXECUTION_STATUS_FILLED
from research_charts.hlm_hedge_service_v1 import should_purge_safe_reset_setup_hline
from research_charts.hlm_live_drawing_ownership_release_v1 import release_stale_real_hedge_drawings_for_preview
from research_charts.hlm_order_exchange_lifecycle_integration_v1 import apply_owned_order_exchange_lifecycle
from research_charts.hlm_setup_actions_v1 import HEDGE_CLOSE_25, RE_HEDGE_50
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from research_charts.workspace_session import reset_workspace_for_tests


def _real_tp_meta(order_id: str) -> dict:
    return {
        "hedge_schema_version": 1,
        "hedge_setup_id": "hlm-doge-tp",
        "hedge_action": "hedge_close_25",
        "owner": "HLM_REAL",
        "execution_status": EXECUTION_STATUS_ACTIVE,
        "armed": True,
        "hlm_exchange_order_id": order_id,
    }


def _real_rh_meta(order_id: str) -> dict:
    return {
        "hedge_schema_version": 1,
        "hedge_setup_id": "hlm-doge-rh",
        "hedge_action": "re_hedge_50",
        "owner": "HLM_REAL",
        "execution_status": EXECUTION_STATUS_ACTIVE,
        "armed": True,
        "hlm_exchange_order_id": order_id,
    }


@pytest.fixture
def env(monkeypatch, tmp_path):
    iso = apply_hlm_test_isolation(monkeypatch, tmp_path)
    monkeypatch.setenv("HLM_TEST_ALLOW_EXCHANGE_MOCK", "1")
    ws = reset_workspace_for_tests()
    sym, sid = "DOGEUSDT", "hlm-doge-terminal-live"
    return {"iso": iso, "ws": ws, "sym": sym, "sid": sid}


def _seed(ws, meta: dict, price: float = 0.046) -> str:
    d = ws._trp["make_hline"](symbol="DOGEUSDT", price=price, created_on_timeframe="5m")
    ws.drawings.add_drawing(d)
    updated = ws._trp["dc_replace"](d, metadata=meta)
    ws.drawings.update_drawing(updated)
    ws.persist_drawings()
    return str(updated.drawing_id)


def test_owned_partial_tp_fill_demotes_chart(env):
    ws, sym, sid = env["ws"], env["sym"], env["sid"]
    oid = "d9ff5429-447a-426c-98cf-c972c660c94a"
    did = _seed(ws, _real_tp_meta(oid))
    preview = {
        "symbol": sym,
        "live_setup_id": sid,
        "action_lines": [
            {
                "live_line_ref": "ll-tp",
                "sim_drawing_id": did,
                "hedge_action": "hedge_close_25",
                "exchange_order_id": oid,
            }
        ],
    }
    session = {
        "symbol": sym,
        "live_setup_id": sid,
        "trade_generation": 5,
        "hedge_lifecycle_p1hfg": {"tp_order_id": oid, "tp_state": "TP_ACTIVE", "tp_ack": True},
        "order_map": {"ll-tp": {"order_id": oid, "hedge_action": "hedge_close_25"}},
    }
    out = apply_owned_order_exchange_lifecycle(
        session,
        ownership={"ownership": "owned", "action": HEDGE_CLOSE_25, "live_line_ref": "ll-tp"},
        observation={"order_id": oid, "order_status": "Filled", "is_filled": True},
        preview=preview,
        workspace=ws,
    )
    assert out.get("exchange_fill_confirmed") is True
    assert session["hedge_lifecycle_p1hfg"]["tp_state"] == TP_FILLED
    meta = dict(ws.drawings.get_drawing(did).metadata or {})
    assert meta.get("execution_status") == EXECUTION_STATUS_FILLED
    assert "hlm_exchange_order_id" not in meta
    assert should_purge_safe_reset_setup_hline(meta, hedge_setup_id="hlm-doge", symbol=sym, live_setup_id=sid)


def test_owned_rehedge_cancel_retires_without_submit(env):
    ws, sym, sid = env["ws"], env["sym"], env["sid"]
    oid = "08802474-7126-4c2a-b43b-cd4b9825f0f8"
    did = _seed(ws, _real_rh_meta(oid))
    preview = {
        "symbol": sym,
        "live_setup_id": sid,
        "action_lines": [
            {
                "live_line_ref": "ll-rh",
                "sim_drawing_id": did,
                "hedge_action": "re_hedge_50",
                "exchange_order_id": oid,
            }
        ],
    }
    session = {
        "symbol": sym,
        "live_setup_id": sid,
        "trade_generation": 5,
        "hedge_lifecycle_p1hfg": {"rehedge_order_id": oid, "rehedge_state": REHEDGE_ACTIVE},
        "order_map": {"ll-rh": {"order_id": oid, "hedge_action": "re_hedge_50"}},
    }
    out = apply_owned_order_exchange_lifecycle(
        session,
        ownership={"ownership": "owned", "action": RE_HEDGE_50, "live_line_ref": "ll-rh"},
        observation={"order_id": oid, "order_status": "Deactivated"},
        preview=preview,
        workspace=ws,
    )
    assert out.get("order_status") == "Deactivated"
    assert session["hedge_lifecycle_p1hfg"].get("rehedge_order_id") is None
    assert session["hedge_lifecycle_p1hfg"].get("rehedge_state") is None
    meta = dict(ws.drawings.get_drawing(did).metadata or {})
    assert meta.get("execution_status") == "CANCELLED"
    assert "hlm_exchange_order_id" not in meta


def test_stale_order_event_does_not_demote_newer_binding(env):
    ws, sym, sid = env["ws"], env["sym"], env["sid"]
    current_oid = "d9ff5429-447a-426c-98cf-c972c660c94a"
    stale_oid = "6f663027-16f1-415a-af80-499e3a0d6554"
    did = _seed(ws, _real_tp_meta(current_oid))
    preview = {
        "symbol": sym,
        "live_setup_id": sid,
        "action_lines": [{"live_line_ref": "ll-tp", "sim_drawing_id": did, "hedge_action": "hedge_close_25"}],
    }
    session = {
        "symbol": sym,
        "live_setup_id": sid,
        "hedge_lifecycle_p1hfg": {"tp_order_id": current_oid},
    }
    apply_owned_order_exchange_lifecycle(
        session,
        ownership={"ownership": "owned", "action": HEDGE_CLOSE_25, "live_line_ref": "ll-tp"},
        observation={"order_id": stale_oid, "order_status": "Filled", "is_filled": True},
        preview=preview,
        workspace=ws,
    )
    meta = dict(ws.drawings.get_drawing(did).metadata or {})
    assert meta.get("hlm_exchange_order_id") == current_oid
    assert meta.get("execution_status") == EXECUTION_STATUS_ACTIVE


def test_tg5_historical_bindings_via_release_terminal_proof(env, monkeypatch):
    ws, sym, sid = env["ws"], env["sym"], env["sid"]
    tp_oid = "d9ff5429-447a-426c-98cf-c972c660c94a"
    rh_oid = "08802474-7126-4c2a-b43b-cd4b9825f0f8"
    tp_id = _seed(ws, _real_tp_meta(tp_oid), price=0.04566)
    rh_id = _seed(ws, _real_rh_meta(rh_oid), price=0.04553)
    preview = {
        "symbol": sym,
        "live_setup_id": sid,
        "hedge_setup_id": "hlm-doge-baee881d",
        "action_lines": [
            {"live_line_ref": "ll-tp", "sim_drawing_id": tp_id, "hedge_action": "hedge_close_25"},
            {"live_line_ref": "ll-rh", "sim_drawing_id": rh_id, "hedge_action": "re_hedge_50"},
        ],
    }
    session = {
        "symbol": sym,
        "live_setup_id": sid,
        "trade_generation": 5,
        "real_session_active": False,
        "entry_submit_status": "ENTRY_POSITION_FLAT_RECONCILED",
        "hedge_lifecycle_p1hfg": {
            "tp_order_id": tp_oid,
            "tp_state": TP_FILLED,
            "tp_ack": True,
            "rehedge_order_id": rh_oid,
            "rehedge_state": REHEDGE_ACTIVE,
        },
        "order_map": {},
    }

    def _terminal(executor, *, symbol, order_id, order_link_id, timeout=2.5, poll_sec=0.2):
        if order_id == tp_oid:
            return {"ok": True, "terminal_confirmed": True, "status": "Filled", "order_id": tp_oid}
        if order_id == rh_oid:
            return {"ok": True, "terminal_confirmed": True, "status": "Deactivated", "order_id": rh_oid}
        return {"ok": False, "terminal_confirmed": False}

    monkeypatch.setattr(
        "research_charts.hlm_live_drawing_ownership_release_v1._resolve_order_terminal_readonly",
        _terminal,
    )
    out = release_stale_real_hedge_drawings_for_preview(
        ws,
        symbol=sym,
        live_setup_id=sid,
        session=session,
        preview=preview,
        open_orders=[],
        executor=MagicMock(),
    )
    assert session["hedge_lifecycle_p1hfg"].get("rehedge_order_id") is None
    assert len(out.get("released") or []) >= 1