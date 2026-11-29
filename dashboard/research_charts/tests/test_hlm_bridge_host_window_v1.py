"""Iframe bridge must call parent HLM APIs (not iframe realm window)."""

from __future__ import annotations

from pathlib import Path

RC = Path(__file__).resolve().parents[2] / "static" / "js" / "research" / "research_charts.js"
HLM = Path(__file__).resolve().parents[2] / "static" / "js" / "research" / "hlm_hedge_manager_v1.js"


def test_attach_bridge_uses_host_window_for_hlm():
    src = RC.read_text(encoding="utf-8")
    anchor = src.find("function attachBridge(pane)")
    assert anchor > 0
    block = src[anchor : anchor + 5200]
    assert "const hostWin = window" in block
    assert "hostWin.HlmHedgeManager" in block
    assert "hostWin.__researchDeleteDrawingAt" in block
    assert "syncFocusSymbolFromPane(pane)" in block


def test_focus_pane_for_hlm_prefers_tile_fullscreen():
    src = RC.read_text(encoding="utf-8")
    fn = src[src.find("function focusPaneForHlm") : src.find("function hlmFocusSymbol")]
    assert "state.paneFs" in fn
    assert "paneFs" in fn


def test_panel_drag_uses_bounding_client_rect():
    hlm = HLM.read_text(encoding="utf-8")
    assert "getBoundingClientRect" in hlm
    assert "ensurePanelPosition" in hlm