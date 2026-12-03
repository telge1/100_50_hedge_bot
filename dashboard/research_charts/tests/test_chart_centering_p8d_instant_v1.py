"""P8D: instant ⟲ centering; overlay refresh async (P8B chart.js unchanged)."""

from __future__ import annotations

from pathlib import Path

DASHBOARD_ROOT = Path(__file__).resolve().parents[2]
RC_JS = DASHBOARD_ROOT / "static" / "js" / "research" / "research_charts.js"
CHART_JS = DASHBOARD_ROOT / "static" / "research_trp" / "chart.js"


def _trp_reset_click_block(text: str) -> str:
    anchor = 'wrap.querySelector(".trp-reset").addEventListener("click", function () {'
    start = text.find(anchor)
    assert start >= 0, "trp-reset handler missing"
    chunk = text[start : start + 600]
    end = chunk.find('wrap.querySelector(".trp-fs")')
    assert end > 0
    return chunk[:end]


def test_trp_reset_calls_reset_view_before_overlay_await():
    block = _trp_reset_click_block(RC_JS.read_text(encoding="utf-8"))
    reset = block.find("chart.resetView")
    overlay_await = block.find("await loadOverlays")
    assert reset >= 0
    assert overlay_await < 0, "centering must not await loadOverlays before reset"
    assert block.find("void loadOverlays") >= reset


def test_p8b_chart_centering_logic_unchanged():
    text = CHART_JS.read_text(encoding="utf-8")
    assert "autoscaleInfoProvider: hlmAwareCandleAutoscale" not in text
    fit = text.split("function fitPriceScaleToVisibleCandles", 1)[1].split("let fitPriceTimer", 1)[0]
    assert "applyFocusedPriceRange" not in fit


def test_drawing_perf_symbols_still_present():
    text = RC_JS.read_text(encoding="utf-8")
    for sym in (
        "applyOptimisticHlinePlacement",
        "await awaitPendingToolSync",
        "activateDrawingToolLocal",
    ):
        assert sym in text


def test_overlay_refresh_is_fire_and_forget_not_awaited_in_handler():
    block = _trp_reset_click_block(RC_JS.read_text(encoding="utf-8"))
    assert "void loadOverlays(pid).catch" in block
    assert block.find("chart.resetView") < block.find("void loadOverlays")