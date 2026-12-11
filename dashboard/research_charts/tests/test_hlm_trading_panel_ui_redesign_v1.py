"""HLM trading panel UI redesign — static structure (no exchange)."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HTML = ROOT / "templates" / "research_charts.html"
CSS = ROOT / "static" / "css" / "research.css"
HLM_JS = ROOT / "static" / "js" / "research" / "hlm_hedge_manager_v1.js"


def test_prepare_long_hidden_but_present_for_optional_handlers():
    src = HTML.read_text(encoding="utf-8")
    chunk = src.split('id="hlmTradePrepareLong"')[1].split(">", 1)[0]
    assert "hidden" in chunk
    assert "PREPARE LONG" in src
    assert src.count('id="hlmLiveStartBtn"') == 1
    assert src.count('id="hlmSafeResetSetupBtn"') == 1


def test_start_and_reset_relocated_below_entry_fields():
    src = HTML.read_text(encoding="utf-8")
    entry_start = src.index('class="hlm-section hlm-trade-entry-section"')
    ops_start = src.index('class="hlm-section hlm-trade-ops-section"')
    start_id = src.index('id="hlmLiveStartBtn"', entry_start)
    reset_id = src.index('id="hlmSafeResetSetupBtn"', entry_start)
    assert start_id < ops_start
    assert reset_id < ops_start
    assert "hlm-primary-actions-row" in src
    assert 'id="hlmLiveStartBtn"' not in src.split("hlm-trade-ops-section")[1].split("</section>", 1)[0]


def test_long_short_card_semantic_classes():
    src = HTML.read_text(encoding="utf-8")
    assert "hlm-pos-card-long" in src
    assert "hlm-pos-card-short" in src
    assert "hlm-entry-panel" in src
    assert "hlm-hedge-rehedge-card" in src


def test_cache_delivery_bumped_for_panel_redesign():
    html = HTML.read_text(encoding="utf-8")
    assert "hlm-panel-resize-viewport-20261211" in html
    assert "hlm-reset-setup-lifecycle-delivery-20261210" in html


def test_panel_resize_uses_viewport_not_fixed_540_cap():
    css = CSS.read_text(encoding="utf-8")
    js = HLM_JS.read_text(encoding="utf-8")
    assert "max-height: min(72vh, 540px)" not in css
    assert "Math.min(540," not in js
    assert "viewportPanelLimits" in js
    assert "clampBodyScrollHeight" in js
    assert "hlmPanelResize" in HTML.read_text(encoding="utf-8")


def test_handlers_unchanged_in_hlm_manager_js():
    js = HLM_JS.read_text(encoding="utf-8")
    assert 'const start = $("hlmLiveStartBtn")' in js or '$("hlmLiveStartBtn")' in js
    assert '$("hlmSafeResetSetupBtn")' in js
    assert '$("hlmTradePrepareLong")' in js


def test_css_primary_action_width_ratio():
    css = CSS.read_text(encoding="utf-8")
    assert re.search(r"\.hlm-primary-actions-row\s*\{[^}]*58fr\s+42fr", css, re.S)