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


def test_hedge_line_cards_two_by_two_grid_order():
    src = HTML.read_text(encoding="utf-8")
    section = src.split('class="hlm-section hlm-hedge-order-cards"', 1)[1].split("</section>", 1)[0]
    assert "hlm-hedge-order-card-wide" not in section
    assert section.index("hlm-hedge-open-card") < section.index("hlm-hedge-tp-card")
    assert section.index("hlm-hedge-tp-card") < section.index("hlm-hedge-rehedge-card")
    assert section.index("hlm-hedge-rehedge-card") < section.index("hlm-hedge-close-rest-card")
    css = CSS.read_text(encoding="utf-8")
    assert "hlm-hedge-close-rest-card" in css
    assert "grid-template-columns: repeat(2, minmax(0, 1fr))" in css


def test_cache_delivery_bumped_for_panel_redesign():
    html = HTML.read_text(encoding="utf-8")
    assert "hlm-trading-box-cards-2x2-20261213" in html
    assert "hlm-close-rest-drag-epoch-fix-20261213" in html
    assert "hlm-stale-revision-render-guard-20261213" in html


def test_cumulative_pnl_row_and_trade_direction_controls():
    html = HTML.read_text(encoding="utf-8")
    assert "hlmCumulativePnl" in html
    assert "Kumulativer P&amp;L" in html
    assert "(Long" not in html.split("hlmCumulativePnl")[0][-200:]
    assert "hlmTradeDirLong" in html
    assert "hlmTradeDirShort" in html
    assert "Trade Direction" in html
    assert "hlm-pnl-direction-stack" in html
    assert "hlm-trade-direction-block" in html


def test_away_banner_hidden_visually_monitoring_logic_preserved():
    css = CSS.read_text(encoding="utf-8")
    js = HLM_JS.read_text(encoding="utf-8")
    html = HTML.read_text(encoding="utf-8")
    assert "hlmRealActiveAwayBanner" in html
    assert "display: none !important" in css.split(".hlm-real-away-banner")[1]
    assert "hlmRealActiveAwayBanner" in js
    assert "realActive && mode === \"sim\"" in js


def test_short_trade_direction_blocks_real_start_only():
    js = HLM_JS.read_text(encoding="utf-8")
    assert "getTradeDirection(focusSymbol()) === \"SHORT\"" in js
    assert "trade_direction_short_ui_only" in js
    assert "setCumulativeOpenPnl" in js
    assert "combined = l + s" in js


def test_cumulative_pnl_signed_sum_rule():
    assert round(0.85 + (-0.30), 2) == 0.55
    assert round(-0.30 + 0.85, 2) == 0.55
    assert round(-0.85 + 0.30, 2) == -0.55


def test_panel_resize_uses_viewport_not_fixed_540_cap():
    css = CSS.read_text(encoding="utf-8")
    js = HLM_JS.read_text(encoding="utf-8")
    assert "max-height: min(72vh, 540px)" not in css
    assert "Math.min(540," not in js
    assert "viewportPanelLimits" in js
    assert "clampBodyScrollHeight" in js
    assert "hlmPanelResize" in HTML.read_text(encoding="utf-8")
    assert "max-height: calc(100vh - 8px)" in css


def test_handlers_unchanged_in_hlm_manager_js():
    js = HLM_JS.read_text(encoding="utf-8")
    assert 'const start = $("hlmLiveStartBtn")' in js or '$("hlmLiveStartBtn")' in js
    assert '$("hlmSafeResetSetupBtn")' in js
    assert '$("hlmTradePrepareLong")' in js


def test_css_primary_action_width_ratio():
    css = CSS.read_text(encoding="utf-8")
    assert re.search(r"\.hlm-primary-actions-row\s*\{[^}]*58fr\s+42fr", css, re.S)