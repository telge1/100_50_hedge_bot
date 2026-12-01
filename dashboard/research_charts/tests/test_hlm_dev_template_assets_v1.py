"""Research template must prefix static assets when behind /developer-charts."""

from __future__ import annotations

from pathlib import Path

TEMPLATE = Path(__file__).resolve().parents[2] / "templates" / "research_charts.html"
SHIM = Path(__file__).resolve().parents[2] / "static" / "js" / "research" / "dash_path_shim_v1.js"


def test_research_template_uses_dash_prefix_for_static():
    text = TEMPLATE.read_text(encoding="utf-8")
    assert '{% set dp = dash_prefix or' in text
    assert 'src="/static/' not in text
    assert 'href="/static/' not in text
    assert '{{ dp }}/static/js/research/hlm_hedge_manager_v1.js' in text
    assert '{{ dp }}/static/js/research/research_charts.js' in text
    assert "hlm-p2f-v1" in text or "hlm-recovery02-v1" in text


def test_dash_path_shim_covers_fetch_xhr_websocket():
    text = SHIM.read_text(encoding="utf-8")
    assert "XMLHttpRequest.prototype.open" in text
    assert "window.WebSocket" in text
    assert "fixHttp" in text or "fixHttp(u)" in text
    assert "sendBeacon" in text


def test_research_charts_routes_http_via_dash_url():
    js = (
        Path(__file__).resolve().parents[2]
        / "static"
        / "js"
        / "research"
        / "research_charts.js"
    ).read_text(encoding="utf-8")
    assert "async function getJson(url, meta)" in js
    assert "url = dashUrl(url);" in js
    assert js.count("url = dashUrl(url);") >= 2