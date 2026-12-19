"""P1HFL-E — first-click assign resolve, pending preview drag, partial TP amend BLOCKED."""

from __future__ import annotations

import sys
from decimal import Decimal
from pathlib import Path

import pytest

DASHBOARD_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(DASHBOARD_ROOT))

from research_charts.hlm_hedge_assign_resolve_v1 import (  # noqa: E402
    is_optimistic_assign_drawing_id,
    resolve_assign_drawing_id,
)
from research_charts.hlm_hedge_schema_v1 import HlmHedgeValidationError  # noqa: E402
from research_charts.hlm_hedge_service_v1 import assign_hedge_action  # noqa: E402
from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache  # noqa: E402
from research_charts.hlm_live_real_session_v1 import HlmLiveRealSession  # noqa: E402
from research_charts.hlm_live_real_store_v1 import save_real_session  # noqa: E402
from research_charts.hlm_live_service_v1 import live_drag, live_prepare  # noqa: E402
from research_charts.workspace_session import reset_workspace_for_tests  # noqa: E402

_DOGE = {
    "symbol": "DOGEUSDT",
    "tick_size": "0.00001",
    "qty_step": "1",
    "min_order_qty": "1",
    "min_notional_value": "5",
    "price_scale": 5,
}


@pytest.fixture
def p1hfle_env(monkeypatch, tmp_path):
    import research_charts.hlm_setup_registry_v1 as reg_mod
    import research_charts.workspace_session as ws_mod

    ud = tmp_path / "ud"
    preview = tmp_path / "live_preview"
    exec_root = tmp_path / "live_real"
    ud.mkdir(parents=True, exist_ok=True)
    preview.mkdir(parents=True, exist_ok=True)
    exec_root.mkdir(parents=True, exist_ok=True)
    monkeypatch.delenv("HLM_LIVE_MOCK_EXECUTION", raising=False)
    monkeypatch.setenv("HLM_LIVE_PREVIEW_ENABLED", "1")
    monkeypatch.setenv("HLM_DEV_MODE", "1")
    monkeypatch.setenv("HLM_DEV_USER_DATA_DIR", str(ud))
    monkeypatch.setenv("HLM_LIVE_PREVIEW_DATA_DIR", str(preview))
    monkeypatch.setenv("HLM_LIVE_REAL_EXEC_DATA_DIR", str(exec_root))
    monkeypatch.setenv("HLM_LIVE_READINESS_MOCK", "1")
    monkeypatch.setenv("HLM_LIVE_V1_POLICY", "1")
    monkeypatch.setattr(ws_mod, "USER_DATA_DIR", ud)
    monkeypatch.setattr(ws_mod, "DRAWINGS_PATH", ud / "drawings.json")
    monkeypatch.setattr(ws_mod, "SETTINGS_PATH", ud / "indicator_settings.json")
    monkeypatch.setattr(reg_mod, "_registry_path", lambda: ud / "hlm_symbol_setups.json")
    clear_instrument_cache_for_tests()
    prime_instrument_cache("DOGEUSDT", _DOGE)
    ws = reset_workspace_for_tests()
    d = ws._trp["make_hline"](symbol="DOGEUSDT", price=float("0.05558"), created_on_timeframe="5m")
    ws.drawings.add_drawing(d)
    ws.persist_drawings()
    assign_hedge_action(ws, drawing_id=d.drawing_id, hedge_action="hedge_open_50", drawing_lane="live")
    ws.persist_drawings()
    return {"ws": ws, "drawing_id": d.drawing_id, "preview_root": preview, "exec_root": exec_root}


def test_resolve_assign_rejects_optimistic_drawing_id(p1hfle_env):
    ws = p1hfle_env["ws"]
    with pytest.raises(HlmHedgeValidationError, match="not persisted"):
        resolve_assign_drawing_id(ws, drawing_id="d-opt-123", overlay_id=None)
    assert is_optimistic_assign_drawing_id("d-opt-9")


def test_resolve_assign_overlay_fallback(p1hfle_env):
    ws = p1hfle_env["ws"]
    did = p1hfle_env["drawing_id"]
    oid = f"{did}:line"
    got = resolve_assign_drawing_id(ws, drawing_id="", overlay_id=oid)
    assert got == did


def test_single_assign_persists_metadata(p1hfle_env):
    ws = p1hfle_env["ws"]
    d2 = ws._trp["make_hline"](symbol="DOGEUSDT", price=float("0.05540"), created_on_timeframe="5m")
    ws.drawings.add_drawing(d2)
    ws.persist_drawings()
    snap = assign_hedge_action(ws, drawing_id=d2.drawing_id, hedge_action="hedge_close_25", trigger_direction="up")
    row = ws.drawings.get_drawing(d2.drawing_id)
    assert (row.metadata or {}).get("hedge_action") == "hedge_close_25"
    assert snap.get("hlm") and snap["hlm"].get("lines")


def test_pending_preview_drag_updates_prepared_trigger(p1hfle_env, monkeypatch):
    monkeypatch.setattr(
        "research_charts.hlm_live_preflight_v1.fetch_linear_last_price_public",
        lambda _sym: Decimal("0.05621"),
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_trigger_guard_v1.trigger_block_for_last_price",
        lambda **kwargs: None,
    )
    ws = p1hfle_env["ws"]
    prep = live_prepare(ws, {"symbol": "DOGEUSDT", "planned_long_qty": "150"})
    line = prep["preview"]["action_lines"][0]
    sid = prep["preview"]["live_setup_id"]
    save_real_session(
        {
            "symbol": "DOGEUSDT",
            "live_setup_id": sid,
            "pending_entry_session_active": True,
            "entry_order_id": "e1",
        },
        root=p1hfle_env["exec_root"],
    )
    out = live_drag(
        ws,
        {
            "symbol": "DOGEUSDT",
            "sim_drawing_id": line["sim_drawing_id"],
            "trigger_price": "0.05520",
            "revision": line.get("revision") or prep["preview"].get("revision"),
        },
    )
    assert out.get("ok") is True
    assert int(out["preview"]["revision"]) >= int(prep["preview"]["revision"]) + 1
    updated = next(
        ln
        for ln in out["preview"]["action_lines"]
        if ln.get("sim_drawing_id") == line["sim_drawing_id"]
    )
    assert Decimal(updated["trigger_price_exchange"]) == Decimal("0.05520")
    assert out.get("exchange_writes") == 0
    assert (out.get("cancel_replace_plan") or {}).get("exchange_writes") == 0


def test_partial_tp_active_blocks_hedge_close_25_exchange_cr(p1hfle_env, monkeypatch):
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    ws = p1hfle_env["ws"]
    dc = ws._trp["make_hline"](symbol="DOGEUSDT", price=float("0.05530"), created_on_timeframe="5m")
    ws.drawings.add_drawing(dc)
    ws.persist_drawings()
    assign_hedge_action(
        ws, drawing_id=dc.drawing_id, hedge_action="hedge_close_25", trigger_direction="up", drawing_lane="live"
    )
    ws.persist_drawings()
    prep = live_prepare(ws, {"symbol": "DOGEUSDT", "planned_long_qty": "150"})
    sid = prep["preview"]["live_setup_id"]
    close_line = next(
        ln for ln in prep["preview"]["action_lines"] if ln.get("hedge_action") == "hedge_close_25"
    )
    save_real_session(
        {
            "symbol": "DOGEUSDT",
            "live_setup_id": sid,
            "real_session_active": True,
            "hedge_lifecycle_p1hfg": {"tp_ack": True, "tp_state": "TP_ACTIVE"},
            "order_map": {close_line["live_line_ref"]: {"order_id": "o-close", "order_link_id": "lnk"}},
        },
        root=p1hfle_env["exec_root"],
    )
    sess = HlmLiveRealSession.open("DOGEUSDT", sid, preview_root=p1hfle_env["preview_root"])
    out = sess.execute_hedge_line_cr(
        line_ref=close_line["live_line_ref"],
        sim_drawing_id=close_line["sim_drawing_id"],
        new_trigger="0.05530",
    )
    assert out.get("blocked") is True
    assert out.get("reason") == "real_partial_tp_amend_blocked_no_safe_path"
    assert int(out.get("actual_exchange_writes") or 0) == 0


def test_frontend_assign_waits_for_persist_hooks_present():
    js = (DASHBOARD_ROOT / "static/js/research/research_charts.js").read_text(encoding="utf-8")
    mgr = (DASHBOARD_ROOT / "static/js/research/hlm_hedge_manager_v1.js").read_text(encoding="utf-8")
    assert "__researchAwaitHlmAssignReady" in js
    assert "d-opt-" in js
    assert "__researchAwaitHlmAssignReady" in mgr
    assert "overlay_id" in mgr