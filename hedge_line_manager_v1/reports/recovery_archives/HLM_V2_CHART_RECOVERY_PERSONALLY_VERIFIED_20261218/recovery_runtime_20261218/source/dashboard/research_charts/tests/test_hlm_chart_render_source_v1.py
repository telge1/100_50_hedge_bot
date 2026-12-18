"""Chart iframe must render hedge hlines with tag + canonical colors."""

from __future__ import annotations

from pathlib import Path

CHART = Path(__file__).resolve().parents[2] / "static" / "research_trp" / "chart.js"


def test_chart_js_hedge_horizontal_renderer():
    src = CHART.read_text(encoding="utf-8")
    assert "function isHedgeHlinePayload" in src
    assert "ov-hline-hedge-label" in src
    assert "hedgeTagTextFromPayload" in src
    assert "HLM_ACTION_LABELS" in src
    block = src[src.find("function renderHorizontal") : src.find("function shouldShowVlineTimestamp")]
    assert "isHedgeHlinePayload(p)" in block
    assert "lineWidth: lineWidth" in block or "lineWidth:" in block