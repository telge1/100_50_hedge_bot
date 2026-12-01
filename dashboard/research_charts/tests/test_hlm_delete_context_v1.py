"""Regression: canonical delete requires selection (hit) before delete_selected."""

from __future__ import annotations

from pathlib import Path

from research_charts.workspace_session import reset_workspace_for_tests

CHART_JS = Path(__file__).resolve().parents[2] / "static" / "research_trp" / "chart.js"


def _ws(tmp_path, monkeypatch):
    import research_charts.workspace_session as ws_mod

    ud = tmp_path / "ud"
    ud.mkdir()
    monkeypatch.setattr(ws_mod, "USER_DATA_DIR", ud)
    monkeypatch.setattr(ws_mod, "DRAWINGS_PATH", ud / "drawings.json")
    monkeypatch.setattr(ws_mod, "SETTINGS_PATH", ud / "indicator_settings.json")
    return reset_workspace_for_tests()


def test_delete_without_selection_fails(tmp_path, monkeypatch):
    ws = _ws(tmp_path, monkeypatch)
    trp = ws._trp
    d = trp["make_hline"](symbol="DOGEUSDT", price=0.1, created_on_timeframe="5m")
    ws.drawings.add_drawing(d)
    snap = ws.delete_selected()
    assert snap["drawing_delete"]["success"] is False
    assert snap["drawing_delete"]["reason"] == "no_selection"


def test_context_menu_delete_captures_hlm_target_before_hide():
    src = CHART_JS.read_text(encoding="utf-8")
    anchor = src.find('const act = btn.getAttribute("data-act")')
    assert anchor > 0
    block = src[anchor : anchor + 2500]
    assert "const hlmTgt = chartContextMenuHlmTarget" in block
    assert block.index("hlmTgt") < block.index("hideChartContextMenu()")
    assert "hlmTgt.drawing_id" in block
    assert ("hlmTgt || simTgt" in block or 'act === "drawing-delete"' in block)
    assert "hlm-sim-fill" in src


def test_root_cause_hit_then_delete(tmp_path, monkeypatch):
    ws = _ws(tmp_path, monkeypatch)
    trp = ws._trp
    d = trp["make_hline"](symbol="DOGEUSDT", price=0.1, created_on_timeframe="5m")
    ws.drawings.add_drawing(d)
    ws.on_hit(f"{d.drawing_id}:line")
    assert ws._selected_drawing_id == d.drawing_id
    snap = ws.delete_selected()
    assert snap["drawing_delete"]["success"] is True