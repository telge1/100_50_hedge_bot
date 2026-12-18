"""DRAWING-DELETE-P2 — symbol clear persists; overlays drop user drawings only."""

from __future__ import annotations

import json

import pytest

from test_research_charts_interaction import _mini, _ws


@pytest.fixture
def client(tmp_path, monkeypatch):
    _ws(tmp_path, monkeypatch)
    return _mini(), tmp_path


def _hline(client, symbol: str, price: float, i: int) -> str:
    client.post("/api/research/drawings/tool", json={"tool": "hline"})
    body = client.post(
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
    assert body.get("selected_id")
    return str(body["selected_id"])


def test_clear_removes_drawings_persist_and_overlays(client):
    api, tmp_path = client
    sym = "DOGEUSDT"
    ids = [_hline(api, sym, 0.05 + i * 0.001, i) for i in range(3)]
    ov_before = api.get("/api/research/overlays", params={"symbol": sym, "timeframe": "5m"}).json()
    user_before = [
        o
        for o in (ov_before.get("overlays") or [])
        if (o.get("metadata") or {}).get("drawing_id") in ids
    ]
    assert len(user_before) == 3
    cleared = api.post("/api/research/drawings/clear", json={"symbol": sym}).json()
    assert cleared.get("success") is not False
    raw = json.loads((tmp_path / "drawings.json").read_text(encoding="utf-8"))
    stored = [d for d in (raw.get("drawings") or []) if d.get("symbol") == sym]
    assert stored == []
    ov_after = api.get("/api/research/overlays", params={"symbol": sym, "timeframe": "5m"}).json()
    user_after = [
        o
        for o in (ov_after.get("overlays") or [])
        if (o.get("metadata") or {}).get("drawing_id") in ids
    ]
    assert user_after == []
    assert ov_after.get("success") is True


def test_clear_other_symbol_unchanged(client):
    api, _tmp = client
    a = _hline(api, "APTUSDT", 1.0, 0)
    b = _hline(api, "DOGEUSDT", 0.05, 1)
    api.post("/api/research/drawings/clear", json={"symbol": "APTUSDT"})
    ov = api.get("/api/research/overlays", params={"symbol": "DOGEUSDT", "timeframe": "5m"}).json()
    doge_ids = {
        (o.get("metadata") or {}).get("drawing_id")
        for o in (ov.get("overlays") or [])
        if (o.get("metadata") or {}).get("drawing_type") == "hline"
    }
    assert b in doge_ids
    ov_a = api.get("/api/research/overlays", params={"symbol": "APTUSDT", "timeframe": "5m"}).json()
    apt_ids = {
        (o.get("metadata") or {}).get("drawing_id")
        for o in (ov_a.get("overlays") or [])
        if (o.get("metadata") or {}).get("drawing_type") == "hline"
    }
    assert a not in apt_ids