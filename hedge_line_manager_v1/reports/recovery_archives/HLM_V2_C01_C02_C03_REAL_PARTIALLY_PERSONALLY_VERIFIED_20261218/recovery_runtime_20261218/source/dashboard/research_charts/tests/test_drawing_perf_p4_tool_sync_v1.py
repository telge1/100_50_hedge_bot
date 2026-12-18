"""DRAWING-PERFORMANCE-P4 — tool/event server ordering (API layer)."""

from __future__ import annotations

import pytest

from test_research_charts_interaction import _mini, _ws


@pytest.fixture
def client(tmp_path, monkeypatch):
    _ws(tmp_path, monkeypatch)
    return _mini()


def test_tool_before_event_hline(client):
    api = client
    api.post("/api/research/drawings/tool", json={"tool": "hline"})
    created = api.post(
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
    assert created.get("selected_id")
    assert created.get("tool") == "select"


def test_rapid_tool_switch_then_event_uses_last_tool(client):
    api = client
    api.post("/api/research/drawings/tool", json={"tool": "hline"})
    api.post("/api/research/drawings/tool", json={"tool": "trend"})
    ev = api.post(
        "/api/research/drawings/event",
        json={
            "type": "point",
            "pane_id": "pane-0",
            "timeframe": "5m",
            "symbol": "DOGEUSDT",
            "time": 1769900000,
            "price": 0.05,
        },
    ).json()
    assert ev.get("pending") is True
    api.post("/api/research/drawings/tool", json={"tool": "hline"})
    line = api.post(
        "/api/research/drawings/event",
        json={
            "type": "point",
            "pane_id": "pane-0",
            "timeframe": "5m",
            "symbol": "DOGEUSDT",
            "time": 1769900100,
            "price": 0.06,
        },
    ).json()
    assert line.get("selected_id")