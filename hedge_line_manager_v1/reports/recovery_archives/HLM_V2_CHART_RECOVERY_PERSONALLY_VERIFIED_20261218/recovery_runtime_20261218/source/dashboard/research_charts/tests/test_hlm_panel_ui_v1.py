"""HLM floating panel UI structure and pane symbol binding."""

from __future__ import annotations

from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
HTML = ROOT / "templates" / "research_charts.html"
RC = ROOT / "static" / "js" / "research" / "research_charts.js"
HLM = ROOT / "static" / "js" / "research" / "hlm_hedge_manager_v1.js"


def test_panel_html_has_no_invalid_motion_closing_tags():
    src = HTML.read_text(encoding="utf-8")
    assert "motion.div" not in src
    assert "</motion.div>" not in src


def test_panel_html_has_compact_layout():
    src = HTML.read_text(encoding="utf-8")
    assert "hlmLongTpSync" in src
    assert "hlmPosSource" in src
    assert "hlm-positions-row" in src
    assert "hlm-primary-actions-row" in src
    assert "hlmPanelResize" in src
    css = (ROOT / "static" / "css" / "research.css").read_text(encoding="utf-8")
    assert "max-height: calc(100vh - 8px)" in css
    assert "hlmLongEntry" in src
    assert "hlmDataSourceChip" in src
    assert "hlmLongTpPrice" in src
    assert "hlmExitStatus" in src
    assert "hlmSnapshotStatus" in src
    assert "hlmPanelSetup" not in src


def test_hlm_manager_uses_focus_symbol_not_global_only():
    src = HLM.read_text(encoding="utf-8")
    assert "__researchHlmFocusSymbol" in src
    assert "researchSymbol" not in src or "focusSymbol" in src


def test_research_charts_exports_hlm_focus_helpers():
    src = RC.read_text(encoding="utf-8")
    assert "window.__researchHlmFocusSymbol" in src
    assert "window.__researchFormatDisplayPrice" in src
    assert "window.__researchFormatPriceFixed" in src
    assert "onFocusSymbolChange" in src


def test_hlm_price_display_retains_decimal_precision():
    rc = RC.read_text(encoding="utf-8")
    hlm = HLM.read_text(encoding="utf-8")
    chart = (ROOT / "static" / "research_trp" / "chart.js").read_text(encoding="utf-8")
    assert "return n.toFixed(digits)" in rc
    assert "__researchFormatDisplayPrice" in hlm
    assert "Math.abs(n) < 0.005" in hlm
    assert "return n.toFixed(digits)" in chart
    assert "String(Number(n.toFixed(digits)))" not in chart


def test_hlm_panel_state_persists_height(tmp_path, monkeypatch):
    from research_charts import hlm_panel_state_v1 as ps

    ud = tmp_path / "ud"
    ud.mkdir()
    monkeypatch.setenv("HLM_DEV_MODE", "1")
    monkeypatch.setenv("HLM_DEV_USER_DATA_DIR", str(ud))
    saved = ps.save_panel_state({"width": 370, "height": 320, "visible": True})
    assert saved["width"] == 370
    assert saved["height"] == 320
    loaded = ps.load_panel_state()
    assert loaded["height"] == 320


def test_chart_exposes_format_display_price():
    chart = ROOT / "static" / "research_trp" / "chart.js"
    assert "formatDisplayPrice" in chart.read_text(encoding="utf-8")