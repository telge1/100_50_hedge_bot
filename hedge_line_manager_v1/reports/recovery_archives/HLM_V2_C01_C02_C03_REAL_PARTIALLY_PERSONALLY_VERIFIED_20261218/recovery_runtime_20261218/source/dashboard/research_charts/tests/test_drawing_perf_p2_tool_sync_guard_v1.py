"""P2: hline guard uses tool sync result by gen, not post-idle toolMode."""

from __future__ import annotations

import time
from pathlib import Path

import pytest

from test_research_charts_interaction import _mini, _ws

DASHBOARD_ROOT = Path(__file__).resolve().parents[2]
RC_JS = DASHBOARD_ROOT / "static" / "js" / "research" / "research_charts.js"


@pytest.fixture
def client(tmp_path, monkeypatch):
    _ws(tmp_path, monkeypatch)
    return _mini()


def test_guard_uses_tool_sync_ok_for_gen_not_tool_mode():
    text = RC_JS.read_text(encoding="utf-8")
    block = text.split("async function handleDrawingEvent", 1)[1].split("async function handleHover", 1)[0]
    assert "toolSyncOkForGen(hlineSyncGen" in block
    assert "toolMode() !== \"hline\"" not in block
    assert "rememberToolSyncResult" in text
    assert "function toolSyncOkForGen" in text


def test_delayed_tool_then_hline_event_persists(client):
    api = client
    api.post("/api/research/drawings/tool", json={"tool": "hline"})
    time.sleep(0.05)
    body = api.post(
        "/api/research/drawings/event",
        json={
            "type": "point",
            "pane_id": "pane-0",
            "timeframe": "5m",
            "symbol": "DOGEUSDT",
            "time": 1769900100,
            "price": 0.056,
        },
    ).json()
    assert body.get("selected_id")
    assert body.get("tool") == "select"


def test_rapid_two_hlines_distinct_ids(client):
    api = client
    api.post("/api/research/drawings/tool", json={"tool": "hline"})
    b1 = api.post(
        "/api/research/drawings/event",
        json={
            "type": "point",
            "pane_id": "pane-0",
            "timeframe": "5m",
            "symbol": "DOGEUSDT",
            "time": 1769900200,
            "price": 0.051,
        },
    ).json()
    api.post("/api/research/drawings/tool", json={"tool": "hline"})
    b2 = api.post(
        "/api/research/drawings/event",
        json={
            "type": "point",
            "pane_id": "pane-0",
            "timeframe": "5m",
            "symbol": "DOGEUSDT",
            "time": 1769900300,
            "price": 0.052,
        },
    ).json()
    assert b1.get("selected_id") and b2.get("selected_id")
    assert b1["selected_id"] != b2["selected_id"]