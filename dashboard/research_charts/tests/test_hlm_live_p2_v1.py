"""HLM LIVE-P2: transfer, drag, START lock (isolated stores)."""

from __future__ import annotations

import asyncio
import hashlib
import json
from pathlib import Path
import sys

import httpx
import pytest
from fastapi import FastAPI

DASHBOARD_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(DASHBOARD_ROOT))

from research_charts.hlm_hedge_service_v1 import assign_hedge_action  # noqa: E402
from research_charts.hlm_instrument_precision_v1 import (  # noqa: E402
    clear_instrument_cache_for_tests,
    prime_instrument_cache,
)
from research_charts.hlm_live_service_v1 import live_drag, live_prepare, live_start  # noqa: E402
from research_charts.hlm_live_store_v1 import resolve_live_preview_dir  # noqa: E402
from research_charts.api import build_router  # noqa: E402
from research_charts.workspace_session import reset_workspace_for_tests  # noqa: E402

_DOGE = {
    "symbol": "DOGEUSDT",
    "tick_size": "0.00001",
    "qty_step": "1",
    "min_order_qty": "1",
    "price_scale": 5,
}


@pytest.fixture
def live_p2_env(monkeypatch, tmp_path):
    import research_charts.hlm_manual_sim_lab_v1 as lab_mod
    import research_charts.hlm_setup_registry_v1 as reg_mod
    import research_charts.workspace_session as ws_mod

    ud = tmp_path / "ud"
    preview = tmp_path / "live_preview"
    ud.mkdir(parents=True, exist_ok=True)
    preview.mkdir(parents=True, exist_ok=True)
    (ud / "sim_lab").mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("HLM_LIVE_PREVIEW_ENABLED", "1")
    monkeypatch.setenv("HLM_DEV_MODE", "1")
    monkeypatch.setenv("HLM_DEV_USER_DATA_DIR", str(ud))
    monkeypatch.setenv("HLM_DEV_POOLS_ROOT", "/home/telgenbuescher/projects/orders_hlm_dev")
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
    trp = ws._trp
    d = trp["make_hline"](symbol="DOGEUSDT", price=float("0.1"), created_on_timeframe="5m")
    ws.drawings.add_drawing(d)
    ws.persist_drawings()
    assign_hedge_action(ws, drawing_id=d.drawing_id, hedge_action="hedge_open_50")
    ws.persist_drawings()
    return {"ws": ws, "drawing_id": d.drawing_id, "ud": ud, "preview": preview}


def test_live_transfer_idempotent_and_sim_unchanged(live_p2_env):
    ws = live_p2_env["ws"]
    ud = live_p2_env["ud"]
    preview = live_p2_env["preview"]
    sim_files_before = list((ud / "sim_lab").glob("*.json"))
    sim_sha_before = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sim_files_before}

    r1 = live_prepare(ws, {"symbol": "DOGEUSDT", "planned_long_qty": "10000"})
    assert r1.get("ok") is True
    assert r1["preview"]["strategy"]["planned_long_qty"] == "10000"
    assert r1["preview"]["exchange_writes"] == 0
    assert len(r1["preview"]["order_plan"]) == 1
    assert r1["preview"].get("prepared_orders")

    r2 = live_prepare(ws, {"symbol": "DOGEUSDT", "planned_long_qty": "10000", "force_refresh": False})
    assert r2.get("idempotent") is True

    sim_sha_after = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sim_files_before}
    assert sim_sha_before == sim_sha_after

    stored = json.loads(list(preview.glob("*.json"))[0].read_text())
    assert stored["action_lines"][0]["sim_drawing_id"] == live_p2_env["drawing_id"]
    assert stored["action_lines"][0]["ownership"] == "HLM_LIVE_PREVIEW"
    meta = ws.drawings.get_drawing(live_p2_env["drawing_id"]).metadata
    assert meta.get("owner") == "HLM_SIM"


def test_live_drag_and_start_locked(live_p2_env, monkeypatch):
    monkeypatch.setattr(
        "research_charts.hlm_live_trigger_guard_v1.trigger_block_for_last_price",
        lambda **kwargs: None,
    )
    ws = live_p2_env["ws"]
    prep = live_prepare(ws, {"symbol": "DOGEUSDT", "planned_long_qty": "5000"})
    line = prep["preview"]["action_lines"][0]

    dj = live_drag(
        ws,
        {
            "symbol": "DOGEUSDT",
            "sim_drawing_id": line["sim_drawing_id"],
            "trigger_price": "0.099",
            "revision": prep["preview"]["revision"],
        },
    )
    assert dj.get("exchange_writes") == 0
    assert dj["updated_line"]["trigger_price_exchange"] != line["trigger_price_exchange"]

    sj = live_start({"symbol": "DOGEUSDT"})
    assert sj.get("blocked") is True
    assert sj.get("live_armed") is False
    assert sj.get("exchange_writes") == 0


def test_live_disabled_without_env(monkeypatch, tmp_path):
    monkeypatch.delenv("HLM_LIVE_PREVIEW_ENABLED", raising=False)
    import research_charts.workspace_session as ws_mod

    ud = tmp_path / "ud"
    ud.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(ws_mod, "USER_DATA_DIR", ud)
    monkeypatch.setattr(ws_mod, "DRAWINGS_PATH", ud / "drawings.json")
    monkeypatch.setattr(ws_mod, "SETTINGS_PATH", ud / "indicator_settings.json")
    reset_workspace_for_tests()
    app = FastAPI()
    app.include_router(build_router(require_auth=lambda: {"u": "t"}, render_template=lambda *a, **k: ""))

    async def _post():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            return await client.post(
                "/api/research/hlm/live/preview/prepare",
                json={"symbol": "DOGEUSDT", "planned_long_qty": "1"},
            )

    r = asyncio.run(_post())
    assert r.status_code == 403


def test_live_preview_store_uses_env_dir(monkeypatch, tmp_path, live_p2_env):
    ws = live_p2_env["ws"]
    custom = tmp_path / "ext_preview"
    custom.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("HLM_LIVE_PREVIEW_DATA_DIR", str(custom))
    live_prepare(ws, {"symbol": "DOGEUSDT", "planned_long_qty": "1000", "force_refresh": True})
    assert list(custom.glob("*.json"))
    assert resolve_live_preview_dir() == custom