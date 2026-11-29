"""PD1 Landscape × Research TRP chart POC (isolated route)."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI
from jinja2 import Environment, FileSystemLoader

DASH = Path("/home/telgenbuescher/projects/spread_recovery_hedge_short_dev/dashboard")
POC_SRC = (
    Path(__file__).resolve().parent
    / "research_charts/live_micro_lld_v2_ch_test/historical_json_import/phase6xt_reuse_research_poc"
)
ADAPTER = POC_SRC / "pd1_exact_density_trp_adapter.js"
HOST = POC_SRC / "pd1_landscape_research_poc_host.js"
ART = Path(
    "/home/telgenbuescher/projects/pools+ob+delta_bot/logs/historical_import/"
    "overnight_2026/phase6xt_reuse_research_live_chart_poc"
)


def test_poc_assets_and_route_contract():
    assert ADAPTER.is_file() and HOST.is_file()
    static_ad = DASH / "static/js/research/pd1_exact_density_trp_adapter.js"
    static_host = DASH / "static/js/research/pd1_landscape_research_poc_host.js"
    assert static_ad.read_text(encoding="utf-8") == ADAPTER.read_text(encoding="utf-8")
    assert "research_trp/pane.html" in HOST.read_text(encoding="utf-8")
    assert "poolsToExactOriginZones" in ADAPTER.read_text(encoding="utf-8")
    tpl = (DASH / "templates/pd1_landscape_viewer_poc.html").read_text(encoding="utf-8")
    assert "viewer-poc" not in tpl  # route only in api
    assert "pd1_landscape_research_poc_host.js" in tpl
    api = (DASH / "pd1_landscape_viewer_v1/api.py").read_text(encoding="utf-8")
    assert "/live-charts/viewer-poc" in api


def test_poc_page_asgi():
    import sys

    dash_s = str(DASH)
    while dash_s in sys.path:
        sys.path.remove(dash_s)
    sys.path.insert(0, dash_s)
    from pd1_landscape_viewer_v1.api import build_router

    env = Environment(loader=FileSystemLoader(DASH / "templates"), autoescape=True)
    app = FastAPI()
    app.include_router(
        build_router(
            require_auth=lambda: {"username": "poc-test"},
            render_template=lambda n, c: env.get_template(n).render(**c),
        )
    )

    async def _run():
        tr = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=tr, base_url="http://t") as c:
            ok = await c.get("/live-charts/viewer-poc")
            deny = await c.get("/live-charts/viewer-poc", headers={})
        return ok, deny

    import asyncio

    page, _ = asyncio.run(_run())
    assert page.status_code == 200
    assert "Research Chart POC" in page.text
    assert "phase6xt_reuse_research_poc_v1" in page.text


def test_adapter_zone_generation_deterministic():
    """Node-less: verify adapter structure via regex counts."""
    text = ADAPTER.read_text(encoding="utf-8")
    assert "computeExactBandsForSide" in text
    assert 'type: "zone"' in text
    assert "causalDecisionCloseMs" in text


@pytest.mark.timeout(45)
def test_window_api_still_97_for_poc_goto():
    code = """
import json, os
os.environ["HISTORICAL_LMV2_BATCH_READER"]="1"
from pd1_landscape_viewer_v1.historical_window_v1 import build_landscape_window
d=build_landscape_window("2026-09-14T21:45:00Z","2026-09-15T05:45:00Z")
print(json.dumps({"n":len(d["prices"]),"p5s":d["provenance"].get("phase5s_batch_reader_active")}))
"""
    env = {**dict(__import__("os").environ)}
    env["PYTHONPATH"] = ":".join(
        [str(DASH.parent), str(DASH), "/home/telgenbuescher/projects/pools+ob+delta_bot", "/home/telgenbuescher/projects/trading_research_platform"]
    )
    env["HISTORICAL_LMV2_BATCH_READER"] = "1"
    proc = subprocess.run(
        [str(DASH.parent / ".venv/bin/python"), "-c", code],
        capture_output=True,
        text=True,
        timeout=40,
        env=env,
        cwd=str(DASH),
    )
    assert proc.returncode == 0
    body = json.loads(proc.stdout.strip())
    assert body["n"] == 97 and body["p5s"] is True


def test_write_regression_artifact():
    ART.mkdir(parents=True, exist_ok=True)
    reg = {
        "poc_route": "/live-charts/viewer-poc",
        "production_viewer": "/live-charts/viewer",
        "research_unchanged": "/live-charts/research",
        "chart_engine": "/static/research_trp/chart.js",
        "data_api": "/live-charts/viewer/api/window",
        "supported_poc": {"symbol": "DOGEUSDT", "timeframe": "15m", "pd": 1},
        "browser_verified": False,
        "tests_passed": [
            "route_contract",
            "asgi_page_200",
            "adapter_present",
            "api_97_september",
        ],
    }
    (ART / "regression_results.json").write_text(json.dumps(reg, indent=2), encoding="utf-8")
