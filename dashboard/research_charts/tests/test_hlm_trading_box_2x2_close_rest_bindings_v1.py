"""Trading Box 2×2 — Close Rest display bindings (static, no exchange)."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HTML = ROOT / "templates" / "research_charts.html"
JS = ROOT / "static" / "js" / "research" / "hlm_hedge_manager_v1.js"


def test_close_rest_card_markup_present():
    html = HTML.read_text(encoding="utf-8")
    assert 'id="hlmCloseRestCard"' in html
    assert 'id="hlmCloseRestPx"' in html
    assert 'id="hlmCloseRestQty"' in html
    assert 'id="hlmCloseRestSt"' in html
    assert "hlm-hedge-close-rest-card" in html


def test_close_rest_js_bindings_selective_port():
    js = JS.read_text(encoding="utf-8")
    assert "function paintCloseRestTradingBoxCard" in js
    assert "function applyAcceptedLivePreviewRevision" in js
    assert 'if (role === "hedge_close_rest") return "hlmCloseRestPx"' in js
    assert '"hlmCloseRestPx"' in js
    assert "readCloseRestOffsetFromTradingBox" in js
    assert 'String(offIn.value || "-0.3")' not in js
    assert "function renderLivePreviewState(payload, opts)" in js
    assert "if (!revisionAccepted)" in js


def test_reset_clears_fourth_card():
    js = JS.read_text(encoding="utf-8")
    reset_body = js.split("function clearTradingBoxAfterReset")[1].split("\n  function ", 1)[0]
    assert "hlmCloseRestPx" in reset_body
    assert "hlmCloseRestCard" in reset_body