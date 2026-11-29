"""TRP iframe must load dev chart assets under /developer-charts prefix."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PANE = ROOT / "static" / "research_trp" / "pane.html"
HOST = ROOT / "static" / "js" / "research" / "research_charts.js"
HTML = ROOT / "templates" / "research_charts.html"
CHART = ROOT / "static" / "research_trp" / "chart.js"


def test_pane_sync_loads_scripts_with_parent_prefix():
    pane = PANE.read_text(encoding="utf-8")
    assert "parent.DASH_URL_PREFIX" in pane
    assert "document.write" in pane
    assert "hlm-p2h6-chart-v1" in pane
    assert "trp_pane_bootstrap_v1.js" not in pane
    assert 'src="/static/research_trp/chart.js' not in pane


def test_pane_does_not_use_async_script_chain():
    pane = PANE.read_text(encoding="utf-8")
    assert "loadNext" not in pane
    assert "appendChild(s)" not in pane


def test_chart_js_uses_domcontentloaded_for_init():
    chart = CHART.read_text(encoding="utf-8")
    assert 'addEventListener("DOMContentLoaded"' in chart
    assert "initChart()" in chart


def test_host_iframe_src_uses_dash_url():
    host = HOST.read_text(encoding="utf-8")
    assert "function dashUrl" in host
    assert 'dashUrl("/static/research_trp/pane.html?v="' in host
    assert "research-hlm-p2h6-v1" in host


def test_dev_banner_chip_in_toolbar_not_sticky():
    html = HTML.read_text(encoding="utf-8")
    assert "hlm-dev-access-chip" in html
    assert "DEVELOPMENT – ORDERS DISABLED" in html
    assert "hlm-dev-access-banner" not in html


def test_chart_has_hedge_label_renderer():
    assert "ov-hline-hedge-label" in CHART.read_text(encoding="utf-8")