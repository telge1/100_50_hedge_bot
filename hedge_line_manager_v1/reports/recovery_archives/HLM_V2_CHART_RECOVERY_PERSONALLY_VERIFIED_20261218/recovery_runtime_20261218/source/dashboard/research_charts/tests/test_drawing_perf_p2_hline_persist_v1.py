"""DRAWING-PERFORMANCE-P2 — hline persist + overlay parity (no browser)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from test_research_charts_interaction import _mini, _ws


@pytest.fixture
def client(tmp_path, monkeypatch):
    _ws(tmp_path, monkeypatch)
    return _mini(), tmp_path


def _create_hline(client, *, symbol: str, price: float, i: int) -> str:
    client.post("/api/research/drawings/tool", json={"tool": "hline"})
    created = client.post(
        "/api/research/drawings/event",
        json={
            "type": "point",
            "pane_id": "pane-0",
            "timeframe": "5m",
            "symbol": symbol,
            "time": 1769900000 + i,
            "price": price,
        },
    ).json()
    assert created.get("selected_id")
    return str(created["selected_id"])


def test_five_hlines_persist_and_overlay_shape(client):
    api, tmp_path = client
    ids = []
    for i in range(5):
        ids.append(_create_hline(api, symbol="DOGEUSDT", price=0.05 + i * 0.001, i=i))
    assert len(set(ids)) == 5
    raw = json.loads((tmp_path / "drawings.json").read_text(encoding="utf-8"))
    stored = [d for d in (raw.get("drawings") or []) if d.get("drawing_type") == "hline"]
    assert len(stored) >= 5
    ov = api.get("/api/research/overlays", params={"symbol": "DOGEUSDT", "timeframe": "5m"}).json()
    ov_ids = {
        (o.get("metadata") or {}).get("drawing_id")
        for o in (ov.get("overlays") or [])
        if (o.get("metadata") or {}).get("drawing_type") == "hline"
    }
    for did in ids:
        assert did in ov_ids


def test_reload_workspace_keeps_hlines(client):
    api, tmp_path = client
    api.post("/api/research/drawings/tool", json={"tool": "hline"})
    did = _create_hline(api, symbol="BTCUSDT", price=101.5, i=0)
    from research_charts.workspace_session import reset_workspace_for_tests, get_workspace

    reset_workspace_for_tests()
    ws = get_workspace()
    assert did in ws.drawings
    drawing = ws.drawings.get_drawing(did)
    assert drawing.drawing_type == "hline"
    assert float(drawing.price or 0) == pytest.approx(101.5)