"""P5B: HLM context menu must work with HLM_SIM_ENABLED (not HLM_DEV_MODE only)."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CHART_JS = ROOT / "static" / "research_trp" / "chart.js"
PANE_HTML = ROOT / "static" / "research_trp" / "pane.html"
TEMPLATE = ROOT / "templates" / "research_charts.html"
HOST_JS = ROOT / "static" / "js" / "research" / "research_charts.js"


def test_chart_js_user_hline_context_hit_bypasses_global_hittest():
    src = CHART_JS.read_text(encoding="utf-8")
    assert "function pickUserHlineAtXY" in src
    assert "function hlmSimContextMenusEnabled" in src
    block = src[src.find("function hlmContextTargetFromEvent") : src.find("function hlmSimFillTargetFromEvent")]
    assert "pickUserHlineAtXY" in block
    assert "hitTestXY(xy.x, xy.y)" not in block
    assert "hlmSimContextMenusEnabled()" in block


def test_host_passes_hlm_sim_flag_to_iframe():
    host = HOST_JS.read_text(encoding="utf-8")
    assert "__RESEARCH_HLM_SIM_ENABLED" in host
    assert "win.__HLM_SIM_ENABLED" in host
    assert "research-chart-price-scale-protection-20261210" in host


def test_template_exposes_hlm_sim_enabled():
    html = TEMPLATE.read_text(encoding="utf-8")
    assert "__RESEARCH_HLM_SIM_ENABLED" in html
    assert "hlm_sim_enabled" in html


def test_pane_cache_buster_bumped():
    pane = PANE_HTML.read_text(encoding="utf-8")
    assert "hlm-p5b-ctx-menu-v1" in pane


def test_assign_menu_labels_unchanged_from_freeze():
    src = CHART_JS.read_text(encoding="utf-8")
    assert "Hedge-Funktion zuweisen" in src
    assert 'hlmCtxBtn("hedge_open_50", "Hedge Open 50 %")' in src
    assert 'data-act="hlm-sim-fill"' in src