"""P5E: Original HLM iframe CSS parity with freeze b001978f (context menu swatches + overlay labels)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
FREEZE = Path("/home/telgenbuescher/projects/spread_hlm_rebuild_dev")
STYLE = ROOT / "static" / "research_trp" / "style.css"
PANE = ROOT / "static" / "research_trp" / "pane.html"
CHART_JS = ROOT / "static" / "research_trp" / "chart.js"

HLM_STYLE_CACHE_BUSTER = "hlm-p5e-original-css-v1"

# Canonical blocks from freeze commit b001978f (iframe style.css).
FREEZE_CTX_BLOCK = """.chart-ctx-menu .chart-ctx-section {
  font-size: 10px;
  letter-spacing: 0.08em;
  text-transform: uppercase;
  color: #8b93a7;
  padding: 6px 12px 4px;
}

.chart-ctx-menu .chart-ctx-sep {
  border: none;
  border-top: 1px solid var(--border);
  margin: 4px 0;
}

.chart-ctx-menu .hlm-ctx-swatch {
  display: inline-block;
  width: 14px;
  height: 3px;
  margin-right: 8px;
  vertical-align: middle;
  border-radius: 1px;
}

.chart-ctx-menu .chart-ctx-delete-line {
  color: #f87171;
}

.chart-ctx-menu .chart-ctx-delete-line:hover {
  background: rgba(248, 113, 113, 0.15);
}"""

FREEZE_OVERLAY_BLOCK = """.ov-zone-label,
.ov-vline-label,
.ov-hline-label,
.ov-hline-hedge-label {
  position: absolute;
  font-size: 10px;
  letter-spacing: 0.04em;
  padding: 1px 5px;
  border-radius: 3px;
  white-space: nowrap;
  pointer-events: none;
}

.ov-hline-hedge {
  position: absolute;
  z-index: 42;
  pointer-events: none;
}

.ov-hline-exit {
  position: absolute;
  z-index: 43;
  pointer-events: none;
}

.ov-hline-exit-label {
  position: absolute;
  left: 14px;
  top: -8px;
  font-size: 11px;
  font-weight: 700;
  line-height: 1.2;
  padding: 0 4px;
  white-space: nowrap;
  pointer-events: none;
  background: rgba(12, 16, 24, 0.78);
  border-radius: 3px;
}

.ov-hline-hedge-label {
  font-size: 11px;
  font-weight: 600;
  line-height: 1.2;
  padding: 0;
  background: transparent;
}"""


def _normalize_css_block(text: str) -> str:
    lines = [ln.rstrip() for ln in text.strip().splitlines()]
    return "\n".join(lines)


def test_style_css_contains_canonical_hlm_context_menu_rules():
    src = STYLE.read_text(encoding="utf-8")
    assert _normalize_css_block(FREEZE_CTX_BLOCK) in _normalize_css_block(src)


def test_style_css_contains_canonical_hlm_overlay_label_rules():
    src = STYLE.read_text(encoding="utf-8")
    assert _normalize_css_block(FREEZE_OVERLAY_BLOCK) in _normalize_css_block(src)


@pytest.mark.parametrize(
    "selector,prop,expected",
    [
        (".hlm-ctx-swatch", "width", "14px"),
        (".hlm-ctx-swatch", "height", "3px"),
        (".hlm-ctx-swatch", "display", "inline-block"),
        (".chart-ctx-delete-line", "color", "#f87171"),
        (".ov-hline-exit-label", "font-size", "11px"),
        (".ov-hline-exit-label", "background", "rgba(12, 16, 24, 0.78)"),
        (".ov-hline-hedge-label", "font-weight", "600"),
        (".ov-hline-hedge", "z-index", "42"),
        (".ov-hline-exit", "z-index", "43"),
    ],
)
def test_hlm_rule_properties(selector: str, prop: str, expected: str):
    src = STYLE.read_text(encoding="utf-8")
    pat = re.compile(
        rf"\.chart-ctx-menu\s+{re.escape(selector.lstrip('.'))}|{re.escape(selector)}",
        re.MULTILINE,
    )
    assert pat.search(src), f"missing selector {selector}"
    # Property must appear after the selector block (loose but stable).
    needle = selector if selector.startswith(".ov") else selector.split()[-1]
    idx = src.find(needle)
    if selector == ".ov-hline-hedge-label" and prop == "font-weight":
        idx = src.rfind(needle)
    assert idx >= 0
    chunk = src[idx : idx + 400]
    assert f"{prop}: {expected}" in chunk or f"{prop}:{expected}" in chunk.replace(" ", "")


def test_pane_iframe_loads_style_with_p5e_cache_buster():
    html = PANE.read_text(encoding="utf-8")
    assert f'var v = "{HLM_STYLE_CACHE_BUSTER}"' in html
    assert "research_trp/style.css?v=" in html


def test_single_and_multi_share_same_pane_stylesheet():
    """Multi chart uses the same pane.html iframe asset as single."""
    html = PANE.read_text(encoding="utf-8")
    assert html.count("research_trp/style.css") >= 1
    rc = (ROOT / "static" / "js" / "research" / "research_charts.js").read_text(encoding="utf-8")
    assert "pane.html" in rc or "/static/research_trp/pane.html" in rc


def test_no_duplicate_conflicting_hlm_swatch_blocks():
    src = STYLE.read_text(encoding="utf-8")
    assert src.count(".chart-ctx-menu .hlm-ctx-swatch {") == 1
    assert src.count(".ov-hline-exit-label {") == 1
    assert src.count(".ov-hline-hedge-label {") == 2  # group + dedicated override


def test_p5c_context_menu_js_unchanged():
    src = CHART_JS.read_text(encoding="utf-8")
    assert "function pickUserHlineAtXY" in src
    assert "function hlmSimContextMenusEnabled" in src
    assert 'class="hlm-ctx-swatch"' in src or "hlm-ctx-swatch" in src


@pytest.mark.skipif(not FREEZE.is_dir(), reason="freeze worktree not available")
def test_integration_hlm_blocks_match_freeze_file():
    freeze_style = FREEZE / "dashboard" / "static" / "research_trp" / "style.css"
    if not freeze_style.is_file():
        pytest.skip("freeze style.css missing on disk")
    freeze = freeze_style.read_text(encoding="utf-8")
    prod = STYLE.read_text(encoding="utf-8")
    assert _normalize_css_block(FREEZE_CTX_BLOCK) in _normalize_css_block(freeze)
    assert _normalize_css_block(FREEZE_OVERLAY_BLOCK) in _normalize_css_block(freeze)
    assert _normalize_css_block(FREEZE_CTX_BLOCK) in _normalize_css_block(prod)
    assert _normalize_css_block(FREEZE_OVERLAY_BLOCK) in _normalize_css_block(prod)