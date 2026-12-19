"""POST /api/research/hlm/private-ws/ensure delegates to ensure_private_ws (authenticated)."""

from __future__ import annotations

import asyncio
from pathlib import Path
import sys

import httpx
from fastapi import FastAPI, HTTPException

DASHBOARD_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(DASHBOARD_ROOT))

from research_charts.api import build_router  # noqa: E402

ENSURE_PATH = "/api/research/hlm/private-ws/ensure"


def _app(*, authenticated: bool) -> FastAPI:
    def _auth():
        if not authenticated:
            raise HTTPException(status_code=401, detail="unauthorized")
        return {"user": "t"}

    app = FastAPI()
    app.include_router(build_router(require_auth=_auth, render_template=lambda *a, **k: ""))
    return app


async def _post(app: FastAPI, payload: dict) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        return await client.post(ENSURE_PATH, json=payload)


def test_private_ws_ensure_requires_auth():
    resp = asyncio.run(_post(_app(authenticated=False), {"symbol": "DOGEUSDT"}))
    assert resp.status_code == 401


def test_private_ws_ensure_delegates_to_service(monkeypatch):
    calls: list[dict[str, object]] = []

    def _fake_ensure(*, symbol=None, wait_timeout_sec=None, reason="panel_open"):
        calls.append({"symbol": symbol, "reason": reason, "wait_timeout_sec": wait_timeout_sec})
        return {"ok": True, "ready": False, "overall": "NOT_READY", "ensured": False}

    monkeypatch.setattr("research_charts.hlm_private_ws_service_v1.ensure_private_ws", _fake_ensure)

    resp = asyncio.run(
        _post(
            _app(authenticated=True),
            {"symbol": "dogeusdt", "reason": "panel_open"},
        )
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["success"] is True
    assert body["overall"] == "NOT_READY"
    assert len(calls) == 1
    assert calls[0]["symbol"] == "DOGEUSDT"
    assert calls[0]["reason"] == "panel_open"
    assert calls[0]["wait_timeout_sec"] is None