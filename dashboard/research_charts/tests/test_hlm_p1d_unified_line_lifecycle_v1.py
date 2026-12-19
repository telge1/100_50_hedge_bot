"""P1D — unified chart + preview line lifecycle."""

from __future__ import annotations

import json
import sys
from decimal import Decimal
from pathlib import Path

import pytest

DASHBOARD_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(DASHBOARD_ROOT))

from research_charts.hlm_hedge_service_v1 import assign_hedge_action  # noqa: E402
from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache  # noqa: E402
from research_charts.hlm_live_real_chart_sync_v1 import merge_drawing_assign_into_preview, real_chart_assign  # noqa: E402
from research_charts.hlm_live_service_v1 import live_drag, live_prepare  # noqa: E402
from research_charts.hlm_live_store_v1 import load_preview, resolve_live_preview_dir  # noqa: E402
from research_charts.workspace_session import reset_workspace_for_tests  # noqa: E402

_DOGE = {
    "symbol": "DOGEUSDT",
    "tick_size": "0.00001",
    "qty_step": "1",
    "min_order_qty": "1",
    "price_scale": 5,
}


@pytest.fixture
def p1d_env(monkeypatch, tmp_path):
    import research_charts.hlm_manual_sim_lab_v1 as lab_mod
    import research_charts.hlm_setup_registry_v1 as reg_mod
    import research_charts.workspace_session as ws_mod

    ud = tmp_path / "ud"
    preview = tmp_path / "live_preview"
    ud.mkdir(parents=True, exist_ok=True)
    preview.mkdir(parents=True, exist_ok=True)
    (ud / "sim_lab").mkdir(parents=True, exist_ok=True)
    monkeypatch.delenv("HLM_LIVE_MOCK_EXECUTION", raising=False)
    monkeypatch.setenv("HLM_LIVE_PREVIEW_ENABLED", "1")
    monkeypatch.setenv("HLM_DEV_MODE", "1")
    monkeypatch.setenv("HLM_DEV_USER_DATA_DIR", str(ud))
    monkeypatch.setenv("HLM_LIVE_PREVIEW_DATA_DIR", str(preview))
    monkeypatch.setenv("HLM_LIVE_READINESS_MOCK", "1")
    monkeypatch.setattr(ws_mod, "USER_DATA_DIR", ud)
    monkeypatch.setattr(ws_mod, "DRAWINGS_PATH", ud / "drawings.json")
    monkeypatch.setattr(ws_mod, "SETTINGS_PATH", ud / "indicator_settings.json")
    monkeypatch.setattr(reg_mod, "_registry_path", lambda: ud / "hlm_symbol_setups.json")
    lab_mod._LAB_DIR_FN = lambda: ud / "sim_lab"
    clear_instrument_cache_for_tests()
    prime_instrument_cache("DOGEUSDT", _DOGE)
    ws = reset_workspace_for_tests()
    d = ws._trp["make_hline"](symbol="DOGEUSDT", price=float("0.05"), created_on_timeframe="5m")
    ws.drawings.add_drawing(d)
    ws.persist_drawings()
    assign_hedge_action(ws, drawing_id=d.drawing_id, hedge_action="hedge_open_50")
    ws.persist_drawings()
    return {"ws": ws, "drawing_id": d.drawing_id, "preview": preview, "ud": ud}


def test_live_preview_drag_unifies_chart_and_preview(p1d_env, monkeypatch):
    monkeypatch.setattr(
        "research_charts.hlm_live_trigger_guard_v1.trigger_block_for_last_price",
        lambda **kwargs: None,
    )
    ws = p1d_env["ws"]
    prep = live_prepare(ws, {"symbol": "DOGEUSDT", "planned_long_qty": "400"})
    line = prep["preview"]["action_lines"][0]
    out = live_drag(
        ws,
        {
            "symbol": "DOGEUSDT",
            "sim_drawing_id": line["sim_drawing_id"],
            "trigger_price": "0.05612",
            "revision": prep["preview"]["revision"],
        },
    )
    assert out.get("ok") is True
    assert out.get("exchange_writes", 0) == 0
    assert out["preview"]["action_lines"][0]["trigger_price_exchange"] == "0.05612"
    assert (out.get("preview") or {}).get("sync_state", {}).get("status") == "SYNCED"
    d = ws.drawings.get_drawing(p1d_env["drawing_id"])
    assert round(d.price, 5) == round(0.05612, 5)
    stored = json.loads((p1d_env["ud"] / "drawings.json").read_text())
    rows = stored if isinstance(stored, list) else stored.get("drawings") or []
    row = next(x for x in rows if x.get("drawing_id") == p1d_env["drawing_id"])
    assert round(row["price"], 5) == round(0.05612, 5)


def test_chart_assign_without_mock_execution(p1d_env):
    ws = p1d_env["ws"]
    prep = live_prepare(ws, {"symbol": "DOGEUSDT", "planned_long_qty": "400", "force_refresh": False})
    sid = prep["preview"]["live_setup_id"]
    d2 = ws._trp["make_hline"](symbol="DOGEUSDT", price=float("0.047"), created_on_timeframe="5m")
    ws.drawings.add_drawing(d2)
    ws.persist_drawings()
    assign_hedge_action(ws, drawing_id=d2.drawing_id, hedge_action="hedge_close_25", trigger_direction="up")
    out = real_chart_assign(
        ws,
        {
            "symbol": "DOGEUSDT",
            "drawing_id": d2.drawing_id,
            "hedge_action": "hedge_close_25",
            "trigger_direction": "up",
        },
        preview_root=p1d_env["preview"],
    )
    assert out.get("ok") is True
    assert str(out.get("line", {}).get("sim_drawing_id") or "") == d2.drawing_id
    assert not str(out.get("line", {}).get("sim_drawing_id") or "").startswith("mock-")
    prev = load_preview("DOGEUSDT", sid, root=p1d_env["preview"])
    ids = [str(x.get("sim_drawing_id")) for x in prev.get("action_lines") or []]
    assert ids.count(d2.drawing_id) == 1
    out2 = real_chart_assign(
        ws,
        {"symbol": "DOGEUSDT", "drawing_id": d2.drawing_id, "hedge_action": "hedge_close_25"},
        preview_root=p1d_env["preview"],
    )
    prev2 = load_preview("DOGEUSDT", sid, root=p1d_env["preview"])
    assert len([x for x in prev2.get("action_lines") or [] if x.get("sim_drawing_id") == d2.drawing_id]) == 1