"""P4B: optimistic hline before tool-sync wait (source order + delayed tool API)."""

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


def test_handle_drawing_event_paints_before_tool_sync_wait():
    text = RC_JS.read_text(encoding="utf-8")
    block = text.split("async function handleDrawingEvent", 1)[1].split("async function handleHover", 1)[0]
    opt = block.find("applyOptimisticHlinePlacement")
    await_sync = block.find("await awaitPendingToolSync()")
    event_post = block.find('sendJson("/api/research/drawings/event"')
    assert opt >= 0 and await_sync >= 0 and event_post >= 0
    assert opt < await_sync < event_post, "expected optimistic paint before tool sync wait before event POST"


def test_delayed_tool_then_event_still_persists(client):
    api = client
    delay_s = 2.0
    started = time.perf_counter()
    api.post("/api/research/drawings/tool", json={"tool": "hline"})
    time.sleep(delay_s)
    body = api.post(
        "/api/research/drawings/event",
        json={
            "type": "point",
            "pane_id": "pane-0",
            "timeframe": "5m",
            "symbol": "DOGEUSDT",
            "time": 1769900000,
            "price": 0.055,
        },
    ).json()
    elapsed_ms = (time.perf_counter() - started) * 1000
    assert elapsed_ms >= delay_s * 900
    assert body.get("selected_id")
    assert body.get("tool") == "select"