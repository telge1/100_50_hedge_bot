"""HLM status lines follow persisted drawings (no setup-registry filter)."""

from __future__ import annotations

from research_charts.hlm_hedge_service_v1 import assign_hedge_action, list_hedge_lines
from research_charts.tests.test_hlm_hedge_v1 import _hline, _ws


def test_list_hedge_lines_includes_drawing_even_if_setup_registry_differs(tmp_path, monkeypatch):
    monkeypatch.setenv("HLM_DEV_MODE", "1")
    monkeypatch.setenv("HLM_DEV_USER_DATA_DIR", str(tmp_path / "ud"))
    ws = _ws(tmp_path, monkeypatch)
    did = _hline(ws)
    assign_hedge_action(ws, drawing_id=did, hedge_action="hedge_open_50")
    drawing = ws.drawings.get_drawing(did)
    meta = dict(drawing.metadata or {})
    meta["hedge_setup_id"] = "hlm-dogeusdt-stale-registry"
    trp = ws._trp
    updated = trp["dc_replace"](drawing, metadata=meta)
    ws.drawings.update_drawing(updated)
    lines = list_hedge_lines(ws, symbol="DOGEUSDT")
    assert len(lines) == 1
    assert lines[0]["hedge_action"] == "hedge_open_50"