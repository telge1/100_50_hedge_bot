"""PD1 landscape dynamic historical window (read-only integration tests)."""

from __future__ import annotations

import asyncio
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI

DASHBOARD_ROOT = Path(__file__).resolve().parent
if str(DASHBOARD_ROOT) not in sys.path:
    sys.path.insert(0, str(DASHBOARD_ROOT))

from pd1_landscape_viewer_v1.api import build_router  # noqa: E402
from pd1_landscape_viewer_v1.historical_window_v1 import (  # noqa: E402
    build_landscape_window,
    landscape_capabilities,
    membership_at_utc,
)


class _AsgiClient:
    def __init__(self, app):
        self._app = app

    def get(self, url: str):
        return asyncio.run(self._run("GET", url))

    def post(self, url: str, json_body: dict):
        return asyncio.run(self._run("POST", url, json_body))

    async def _run(self, method: str, url: str, body: dict | None = None):
        transport = httpx.ASGITransport(app=self._app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            if method == "GET":
                return await client.get(url)
            return await client.post(url, json=body)


def _mini():
    app = FastAPI()
    app.include_router(
        build_router(require_auth=lambda: {"username": "t"}, render_template=lambda n, c: "")
    )
    return _AsgiClient(app)


def test_capabilities_endpoint():
    client = _mini()
    res = client.get("/live-charts/viewer/api/capabilities")
    assert res.status_code == 200
    data = res.json()
    assert data["pool_detail"] == 1
    assert data["dynamic_historical"] is True
    assert "data_available_from" in data


def test_window_rejects_oversized_span():
    client = _mini()
    res = client.post(
        "/live-charts/viewer/api/window",
        {"from_utc": "2026-08-01T00:00:00Z", "to_utc": "2026-08-10T00:00:00Z"},
    )
    assert res.status_code == 422
    assert res.json()["code"] == "INVALID_REQUEST"


@pytest.mark.integration
def test_build_window_bundle_period_has_pools_and_prices():
    payload = build_landscape_window("2026-07-29T00:00:00Z", "2026-07-31T23:55:00Z")
    assert payload["pools"]
    assert payload["prices"]
    assert payload["meta"]["period_start"].startswith("2026-07-2")
    assert payload["provenance"]["remaining"] is False


@pytest.mark.integration
def test_pilot_september_window():
    payload = build_landscape_window("2026-09-14T20:00:00Z", "2026-09-15T06:00:00Z")
    assert any(p["pool_id"] for p in payload["pools"])
    assert len(payload["prices"]) > 10


@pytest.mark.integration
def test_causality_known_at_not_after_asof():
    """Origin with known_at after pilot B must not appear in membership at pilot B."""
    mem_b = membership_at_utc("2026-09-05T10:00:00Z")
    t_b = datetime(2026, 9, 5, 10, 0, tzinfo=timezone.utc)
    for m in mem_b["members"]:
        ka = m.get("known_at")
        if not ka:
            continue
        known = datetime.fromisoformat(str(ka).replace("Z", "+00:00"))
        assert known <= t_b, f"{m['pool_id']} known_at {ka} after as-of"


@pytest.mark.integration
def test_bundle_regression_pool_id_set_subset():
    bundle_pools = json.loads(
        (
            DASHBOARD_ROOT.parents[2]
            / "logs/historical_import/overnight_2026/phase6xt_pd1_landscape_replay_v1/viewer/data/pools.json"
        ).read_text(encoding="utf-8")
    )
    ref_asof = "2026-08-01T18:55:00Z"
    dyn = build_landscape_window("2026-08-01T12:00:00Z", "2026-08-01T23:55:00Z")
    bundle_ids = {p["pool_id"] for p in bundle_pools if _active_at(bundle_pools, p, ref_asof)}
    dyn_ids = {p["pool_id"] for p in dyn["pools"] if _active_at(dyn["pools"], p, ref_asof)}
    assert bundle_ids == dyn_ids


def _active_at(pools, pl, iso: str) -> bool:
    t = datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp() * 1000
    for seg in pl.get("segments") or []:
        a = datetime.fromisoformat(seg[0].replace("Z", "+00:00")).timestamp() * 1000
        b = datetime.fromisoformat(seg[1].replace("Z", "+00:00")).timestamp() * 1000
        if a <= t <= b:
            return True
    return False
