"""TRP iframe must load dev chart assets under /developer-charts prefix."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PANE = ROOT / "static" / "research_trp" / "pane.html"
BOOT = ROOT / "static" / "research_trp" / "trp_pane_bootstrap_v1.js"
HOST = ROOT / "static" / "js" / "research" / "research_charts.js"
HTML = ROOT / "templates" / "research_charts.html"


def test_pane_uses_parent_prefix_bootstrap():
    pane = PANE.read_text(encoding="utf-8")
    assert "parent.DASH_URL_PREFIX" in pane
    assert "trp_pane_bootstrap_v1.js" in pane
    assert 'src="/static/research_trp/chart.js' not in pane


def test_pane_bootstrap_loads_dev_chart_stack():
    boot = BOOT.read_text(encoding="utf-8")
    assert "hlm-p2h5-chart-v1" in boot
    assert "ov-hline-hedge" not in boot
    chart = (ROOT / "static" / "research_trp" / "chart.js").read_text(encoding="utf-8")
    assert "ov-hline-hedge-label" in chart


def test_host_iframe_src_uses_dash_url():
    host = HOST.read_text(encoding="utf-8")
    assert "function dashUrl" in host
    assert 'dashUrl("/static/research_trp/pane.html?v="' in host
    assert "research-hlm-p2h5-v1" in host


def test_dev_banner_chip_in_toolbar_not_sticky():
    html = HTML.read_text(encoding="utf-8")
    assert "hlm-dev-access-chip" in html
    assert "DEVELOPMENT – ORDERS DISABLED" in html
    assert "hlm-dev-access-banner" not in html