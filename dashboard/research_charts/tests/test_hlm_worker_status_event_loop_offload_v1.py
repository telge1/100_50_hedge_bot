"""P8 — /worker/status must not block the FastAPI event loop (RCA shared-resource contention)."""

from __future__ import annotations

import asyncio
import inspect
import time
from pathlib import Path
import sys

import httpx
from fastapi import FastAPI, HTTPException

DASHBOARD_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(DASHBOARD_ROOT))

from research_charts.api import build_router  # noqa: E402

STATUS_PATH = "/api/research/hlm/worker/status"
_SLOW_SEC = 0.22
_TICK_SEC = 0.04


def _app(*, authenticated: bool) -> FastAPI:
    def _auth():
        if not authenticated:
            raise HTTPException(status_code=401, detail="unauthorized")
        return {"user": "t"}

    app = FastAPI()
    app.include_router(build_router(require_auth=_auth, render_template=lambda *a, **k: ""))
    return app


def _worker_status_endpoint(app: FastAPI):
    for route in app.routes:
        if getattr(route, "path", None) == STATUS_PATH:
            return route.endpoint
    raise AssertionError(f"missing route {STATUS_PATH}")


def test_worker_status_route_is_sync_for_threadpool():
    endpoint = _worker_status_endpoint(_app(authenticated=True))
    assert not inspect.iscoroutinefunction(endpoint)


def test_worker_status_requires_auth():
    resp = asyncio.run(_get(_app(authenticated=False)))
    assert resp.status_code == 401


async def _get(app: FastAPI) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        return await client.get(STATUS_PATH)


def test_worker_status_response_body_unchanged(monkeypatch):
    payload = {"success": True, "worker_online": True, "setup_state": {"x": 1}}

    monkeypatch.setattr("research_charts.hlm_worker_status_v1.load_worker_status", lambda: dict(payload))
    monkeypatch.setattr(
        "research_charts.hlm_autonomous_worker_v1.autonomous_worker_status_snapshot",
        lambda: {"running": True},
    )

    resp = asyncio.run(_get(_app(authenticated=True)))
    assert resp.status_code == 200
    body = resp.json()
    assert body["worker_online"] is True
    assert body["setup_state"] == {"x": 1}
    assert body["autonomous_worker_live"] == {"running": True}


def test_worker_status_slow_load_does_not_block_event_loop(monkeypatch):
    def _slow_load():
        time.sleep(_SLOW_SEC)
        return {"success": True, "worker_online": False}

    monkeypatch.setattr("research_charts.hlm_worker_status_v1.load_worker_status", _slow_load)
    monkeypatch.setattr(
        "research_charts.hlm_autonomous_worker_v1.autonomous_worker_status_snapshot",
        lambda: {},
    )

    ticks: list[float] = []

    async def _heartbeat():
        end = time.monotonic() + _SLOW_SEC * 0.95
        while time.monotonic() < end:
            await asyncio.sleep(_TICK_SEC)
            ticks.append(time.monotonic())

    async def _run():
        hb = asyncio.create_task(_heartbeat())
        resp = await _get(_app(authenticated=True))
        await hb
        return resp

    resp = asyncio.run(_run())
    assert resp.status_code == 200
    assert resp.json().get("worker_online") is False
    # With sync route on threadpool, heartbeat ticks continue during the slow status read.
    assert len(ticks) >= 3, f"event loop blocked; ticks={len(ticks)}"