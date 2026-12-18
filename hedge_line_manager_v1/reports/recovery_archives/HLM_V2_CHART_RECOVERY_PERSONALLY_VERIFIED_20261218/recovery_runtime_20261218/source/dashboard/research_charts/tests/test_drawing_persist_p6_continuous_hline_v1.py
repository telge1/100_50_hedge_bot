"""P6: optimistic hline preserved across loadOverlays + in-place reconcile."""

from __future__ import annotations

import subprocess
import time
from pathlib import Path

import pytest

from test_research_charts_interaction import _mini, _ws

DASHBOARD_ROOT = Path(__file__).resolve().parents[2]
RC_JS = DASHBOARD_ROOT / "static" / "js" / "research" / "research_charts.js"
NODE_TEST = DASHBOARD_ROOT / "tests" / "test_drawing_persist_p6_overlay_preserve_v1.js"


@pytest.fixture
def client(tmp_path, monkeypatch):
    _ws(tmp_path, monkeypatch)
    return _mini(), tmp_path


def test_p6_helpers_present_in_host_js():
    text = RC_JS.read_text(encoding="utf-8")
    assert "mergeOverlaysKeepingInFlightHlines" in text
    assert "isInFlightOptimisticHlineOverlay" in text
    block = text.split("function reconcileOptimisticHline", 1)[1].split("function rollbackOptimisticHline", 1)[0]
    assert "optOverlayId" in block or 'optimistic.drawingId + ":line"' in block
    assert 'buildOptimisticHlineOverlay(selectedId' not in block


def test_node_async_overlay_race():
    r = subprocess.run(
        ["node", str(NODE_TEST)],
        cwd=str(DASHBOARD_ROOT),
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert r.returncode == 0, r.stderr or r.stdout


def test_five_hlines_distinct_after_delayed_overlay_sim(client):
    api, _tmp = client
    ids = []
    for i in range(5):
        api.post("/api/research/drawings/tool", json={"tool": "hline"})
        time.sleep(0.02)
        body = api.post(
            "/api/research/drawings/event",
            json={
                "type": "point",
                "pane_id": "pane-0",
                "timeframe": "5m",
                "symbol": "DOGEUSDT",
                "time": 1769901000 + i,
                "price": 0.06 + i * 0.001,
            },
        ).json()
        assert body.get("selected_id")
        ids.append(body["selected_id"])
        api.get("/api/research/overlays", params={"symbol": "DOGEUSDT", "timeframe": "5m"})
    assert len(set(ids)) == 5