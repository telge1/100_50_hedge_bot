"""P17AR — Research chart HTTP delivery + P17AQ catalog (not unit-only)."""

from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI

DASH = Path(__file__).resolve().parents[1]
ROOT = Path(__file__).resolve().parents[4]
if str(DASH) not in sys.path:
    sys.path.insert(0, str(DASH))


class _AsgiClient:
    def __init__(self, app: FastAPI):
        self.app = app

    def get(self, path: str, **kwargs):
        async def _go():
            transport = httpx.ASGITransport(app=self.app)
            async with httpx.AsyncClient(
                transport=transport, base_url="http://testserver", follow_redirects=True
            ) as client:
                return await client.get(path, **kwargs)

        return asyncio.run(_go())


@pytest.fixture
def pools_root() -> Path:
    os.environ["POOLS_OB_DELTA_BOT_ROOT"] = str(ROOT)
    return ROOT


@pytest.fixture
def research_client(pools_root: Path, tmp_path, monkeypatch):
    import research_charts.workspace_session as ws_mod
    from research_charts.api import build_router

    monkeypatch.setattr(ws_mod, "USER_DATA_DIR", tmp_path)
    monkeypatch.setattr(ws_mod, "DRAWINGS_PATH", tmp_path / "drawings.json")
    monkeypatch.setattr(ws_mod, "SETTINGS_PATH", tmp_path / "indicator_settings.json")
    ws_mod.reset_workspace_for_tests()

    def _auth():
        return {"username": "p17ar"}

    page_html = (DASH / "templates" / "research_charts.html").read_text(encoding="utf-8")
    js_src = (DASH / "static/js/research/research_charts.js").read_text(encoding="utf-8")

    def _render(name, context):
        assert name == "research_charts.html"
        return page_html

    app = FastAPI()
    app.include_router(build_router(require_auth=_auth, render_template=_render))
    return _AsgiClient(app), app, page_html, js_src


def test_p17ar_html_and_js_contain_p17aq_controls(research_client) -> None:
    _client, _app, page_html, js_src = research_client
    for needle in (
        "researchP17AqExecutedOverlay",
        "researchP17AqExecutedSignal",
        "researchP17AqAugustDiagOverlay",
        "researchP17AqAugustDiagSignal",
        "researchP17AqWrap",
        "p17aq-executed-overlay",
        "p17aq-august-diagnostic-overlay",
    ):
        assert needle in page_html or needle in js_src, needle
    res = _client.get("/live-charts/research")
    assert res.status_code == 200
    body = res.text
    assert "researchP17AqExecutedOverlay" in body
    assert "researchP17AqAugustDiagSignal" in body
    assert "p17as-1" in body


def test_p17as_central_nav_and_archive_in_html(research_client) -> None:
    _client, _app, page_html, js_src = research_client
    for needle in (
        "researchP17NavRow",
        "researchP17SignalGroup",
        "researchP17SignalPick",
        "researchP17MarkersToggle",
        "researchArchivePanel",
        "Executed · 11 Trades",
        "August Diagnostic · 58 Kandidaten",
    ):
        assert needle in page_html, needle
    for needle in (
        "syncP17CentralNavUi",
        "researchP17SignalPick",
        "p17NavGroupKey",
    ):
        assert needle in js_src, needle
    res = _client.get("/live-charts/research")
    body = res.text
    assert 'id="researchArchivePanel"' in body
    assert "researchP17SignalGroup" in body
    assert "Erweiterte Indikatoren" in body


def test_p17as_executed_and_august_signal_list_lengths(research_client) -> None:
    client, _app, _, _ = research_client
    res = client.get("/api/research/workspace")
    pq = res.json().get("p17aq") or {}
    assert len(pq.get("executed_signals") or []) == 11
    assert len(pq.get("august_signals") or []) == 58
    exec_utcs = [s.get("entry_utc") for s in pq["executed_signals"]]
    assert exec_utcs == sorted(exec_utcs)
    aug_utcs = [s.get("entry_utc") for s in pq["august_signals"]]
    assert aug_utcs == sorted(aug_utcs)


def test_p17ar_workspace_catalog_counts(research_client, pools_root: Path) -> None:
    client, _app, _, _ = research_client
    res = client.get("/api/research/workspace")
    assert res.status_code == 200
    data = res.json()
    pq = data.get("p17aq") or {}
    assert pq.get("executed_count") == 11
    assert pq.get("august_count") == 58
    x30 = next(
        s
        for s in pq.get("executed_signals") or []
        if s.get("cross_id") == "6M-X-30"
    )
    assert x30["entry_utc"] == "2026-06-10T05:25:00Z"
    assert float(x30["entry_price"]) == pytest.approx(0.08335)


def test_p17ar_overlays_api_after_enable(research_client) -> None:
    _client, app, _, _ = research_client

    async def _run():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as c:
            snap_res = await c.post(
                "/api/research/p17aq-executed-overlay",
                json={"enabled": True, "symbol": "DOGEUSDT"},
            )
            snap = snap_res.json()
            assert snap["p17aq"]["loaded_executed_positions"] == 11
            assert snap["p17aq"]["loaded_executed_markers"] == 11
            ov_res = await c.get(
                "/api/research/overlays",
                params={"symbol": "DOGEUSDT", "timeframe": "5m"},
            )
            return ov_res

    ov_res = asyncio.run(_run())
    assert ov_res.status_code == 200
    overlays = ov_res.json().get("overlays") or []
    pos = [o for o in overlays if o.get("type") == "position"]
    markers = [o for o in overlays if o.get("type") == "marker"]
    assert len(pos) >= 11
    assert len(markers) >= 11
    x30_ts = int(
        __import__("datetime")
        .datetime.fromisoformat("2026-06-10T05:25:00+00:00")
        .timestamp()
    )
    hit = [
        m
        for m in markers
        if m.get("timestamp") == x30_ts and abs(float(m.get("price") or 0) - 0.08335) < 1e-6
    ]
    assert hit, "expected X-30 entry marker in overlays API"
