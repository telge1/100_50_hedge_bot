"""Assign API: mirrors parent handleAssign after drawings exist."""

from __future__ import annotations

from pathlib import Path
import asyncio

import httpx
from fastapi import FastAPI

DASHBOARD_ROOT = Path(__file__).resolve().parents[2]
import sys

sys.path.insert(0, str(DASHBOARD_ROOT))

from research_charts.api import build_router  # noqa: E402
from research_charts.workspace_session import reset_workspace_for_tests  # noqa: E402


def _client(tmp_path, monkeypatch):
    import research_charts.workspace_session as ws_mod

    ud = tmp_path / "ud"
    ud.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("HLM_SIM_ENABLED", "1")
    monkeypatch.setenv("HLM_DEV_MODE", "1")
    monkeypatch.setenv("HLM_DEV_USER_DATA_DIR", str(ud))
    monkeypatch.setattr(ws_mod, "USER_DATA_DIR", ud)
    monkeypatch.setattr(ws_mod, "DRAWINGS_PATH", ud / "drawings.json")
    monkeypatch.setattr(ws_mod, "SETTINGS_PATH", ud / "indicator_settings.json")
    reset_workspace_for_tests()

    app = FastAPI()
    app.include_router(build_router(require_auth=lambda: {"u": "t"}, render_template=lambda *a, **k: ""))

    async def _post(path: str, payload: dict):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            return await client.post(path, json=payload)

    async def _get(path: str):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            return await client.get(path)

    def post(path: str, payload: dict):
        return asyncio.run(_post(path, payload))

    def get(path: str):
        return asyncio.run(_get(path))

    return post, get, ud


def test_assign_then_status_lists_line(tmp_path, monkeypatch):
    post, get, ud = _client(tmp_path, monkeypatch)
    import research_charts.workspace_session as ws_mod

    ws = ws_mod.get_workspace()
    trp = ws._trp
    d = trp["make_hline"](symbol="DOGEUSDT", price=0.05523, created_on_timeframe="5m")
    ws.drawings.add_drawing(d)
    ws.persist_drawings()

    r = post(
        "/api/research/hlm/hedge/assign",
        {"drawing_id": d.drawing_id, "hedge_action": "hedge_open_50"},
    )
    assert r.status_code == 200
    data = r.json()
    assert data.get("hlm")
    assert any(row.get("drawing_id") == d.drawing_id for row in data["hlm"].get("lines") or [])

    stored = ws_mod.get_workspace().drawings.get_drawing(d.drawing_id)
    assert stored.metadata.get("hedge_action") == "hedge_open_50"

    r2 = get("/api/research/hlm/status?symbol=DOGEUSDT")
    assert r2.status_code == 200
    st = r2.json()
    assert any(row.get("drawing_id") == d.drawing_id for row in st.get("lines") or [])

    ovs = ws_mod.get_workspace().composed_overlays("DOGEUSDT", "5m")
    hov = next(o for o in ovs if (o.get("metadata") or {}).get("drawing_id") == d.drawing_id)
    assert hov.get("metadata", {}).get("hedge_action") == "hedge_open_50"
    assert "HEDGE OPEN 50%" in str(hov.get("label_text", ""))
    assert ud.joinpath("drawings.json").read_text().find("hedge_open_50") > 0