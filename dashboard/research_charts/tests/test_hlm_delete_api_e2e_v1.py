"""API sequence mirrors browser context-menu delete: hit then delete."""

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

    def post(path: str, payload: dict):
        return asyncio.run(_post(path, payload))

    return post, ud


def test_api_hit_then_delete_removes_hline(tmp_path, monkeypatch):
    post, ud = _client(tmp_path, monkeypatch)
    import research_charts.workspace_session as ws_mod

    ws = ws_mod.get_workspace()
    trp = ws._trp
    d = trp["make_hline"](symbol="DOGEUSDT", price=0.12, created_on_timeframe="5m")
    ws.drawings.add_drawing(d)
    ws.persist_drawings()

    r1 = post(
        "/api/research/drawings/event",
        {
            "type": "hit",
            "overlay_id": f"{d.drawing_id}:line",
            "symbol": "DOGEUSDT",
            "timeframe": "5m",
        },
    )
    assert r1.status_code == 200
    hit = r1.json()
    assert hit.get("selected_id") == d.drawing_id

    r2 = post("/api/research/drawings/delete", {})
    assert r2.status_code == 200
    deleted = r2.json()
    assert deleted.get("drawing_delete", {}).get("success") is True
    assert d.drawing_id not in ws_mod.get_workspace().drawings
    assert ud.joinpath("drawings.json").is_file()
    assert d.drawing_id not in ud.joinpath("drawings.json").read_text()