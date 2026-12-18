"""Price-scale pointer-downs must not start drawing or order-line drags.

Static source contracts plus a Node evaluation of the extracted ownership
helpers. This is not a browser harness.
"""

from __future__ import annotations

import subprocess
from pathlib import Path
from shutil import which

import pytest

DASHBOARD_ROOT = Path(__file__).resolve().parents[2]
CHART_JS = DASHBOARD_ROOT / "static" / "research_trp" / "chart.js"
PANE_HTML = DASHBOARD_ROOT / "static" / "research_trp" / "pane.html"
HOST_JS = DASHBOARD_ROOT / "static" / "js" / "research" / "research_charts.js"
TEMPLATE = DASHBOARD_ROOT / "templates" / "research_charts.html"
CACHE_TOKEN = "chart-price-scale-order-drag-protection-20261210"
HOST_CACHE = "hlm-reset-setup-lifecycle-delivery-20261210"
IFRAME_ASSET_V = "research-chart-price-scale-protection-reset-setup-20261210"
_NODE = which("node")


def _src() -> str:
    return CHART_JS.read_text(encoding="utf-8")


def _fn_block(src: str, name: str) -> str:
    key = f"function {name}("
    start = src.index(key)
    brace = src.index("{", start)
    depth = 0
    for i in range(brace, len(src)):
        ch = src[i]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return src[start : i + 1]
    raise AssertionError(f"unterminated function {name}")


def _on_pointer_down_head(src: str) -> str:
    start = src.index("function onPointerDown(ev)")
    wall = src.index("wallBpHitTest", start)
    return src[start:wall]


# ---------------------------------------------------------------------------
# Static source contracts
# ---------------------------------------------------------------------------


def test_cache_buster_points_at_protected_chart_js():
    pane = PANE_HTML.read_text(encoding="utf-8")
    assert f"chart.js?v={CACHE_TOKEN}" in pane
    assert "chart.js?v=hlm-close-rest-signed-pct-20261210" not in pane


def test_complete_frontend_cache_delivery_chain():
    host = HOST_JS.read_text(encoding="utf-8")
    html = TEMPLATE.read_text(encoding="utf-8")
    pane = PANE_HTML.read_text(encoding="utf-8")
    chart = _src()
    assert f'research_charts.js?v={HOST_CACHE}' in html
    assert f'ASSET_V = "{IFRAME_ASSET_V}"' in host
    assert 'pane.html?v=" + ASSET_V' in host
    assert f"chart.js?v={CACHE_TOKEN}" in pane
    assert "function claimPriceScalePointerDown" in chart
    assert "function rawChartXYFromEvent" in chart
    assert "research-hlm-p5b-ctx-v1" not in host
    assert "research_charts.js?v=hlm-initial-tp-overlay-dedupe-20261210" not in html


def test_raw_xy_helper_does_not_clamp():
    raw = _fn_block(_src(), "rawChartXYFromEvent")
    assert "clampPlotXY" not in raw
    assert "getBoundingClientRect" in raw
    assert "ev.clientX" in raw


def test_xy_from_event_still_clamps_for_in_progress_drags():
    block = _fn_block(_src(), "xyFromEvent")
    assert "rawChartXYFromEvent" in block
    assert "clampPlotXY" in block


def test_price_scale_x_uses_live_plot_geometry():
    src = _src()
    scale = _fn_block(src, "isPriceScaleInteractionX")
    plot = _fn_block(src, "isPlotInteractionX")
    maxx = _fn_block(src, "plotInteractionMaxX")
    width = _fn_block(src, "priceAxisWidth")
    right = _fn_block(src, "plotRightX")
    assert "plotInteractionMaxX()" in scale
    assert "plotInteractionMaxX()" in plot
    assert "plotRightX()" in maxx
    assert 'chart.priceScale("right")' in width
    assert "ps.width()" in width
    assert "timeScale().width()" in right
    assert "64" not in scale
    assert "72" not in scale


def test_pointer_down_claims_scale_before_hit_tests():
    head = _on_pointer_down_head(_src())
    claim = head.find("claimPriceScalePointerDown(ev)")
    xy = head.find("xyFromEvent(ev)")
    assert claim >= 0
    assert xy > claim
    assert "wallBpHitTest" not in head
    assert "hitTestXY" not in head
    assert "stopImmediatePropagation" not in head
    assert "dragState =" not in head


def test_claim_helper_does_not_consume_native_scale_events():
    claim = _fn_block(_src(), "claimPriceScalePointerDown")
    assert "preventDefault" not in claim
    assert "stopPropagation" not in claim
    assert "stopImmediatePropagation" not in claim
    assert "rawChartXYFromEvent" in claim
    assert "isPriceScaleInteractionX" in claim
    assert "notePriceScaleGesture" in claim


def test_move_and_up_honor_pointer_id_ownership():
    src = _src()
    move = _fn_block(src, "onPointerMove")
    up = _fn_block(src, "onPointerUp")
    lost = _fn_block(src, "onLostPointerCapture")
    blur = _fn_block(src, "onWindowBlur")
    mouseout = _fn_block(src, "onDocumentMouseOut")
    assert move.find("isPriceScaleGestureActive") < move.find("wallBpDrag")
    assert move.find("isPriceScaleGestureActive") < move.find("dragState")
    assert "clearPriceScaleGesture(ev && ev.pointerId)" in up
    assert "clearPriceScaleGesture(ev && ev.pointerId)" in lost
    assert "clearPriceScaleGesture()" in blur
    assert "clearPriceScaleGesture()" in mouseout


def test_visual_axis_labels_unchanged():
    src = _src()
    render = _fn_block(src, "renderHorizontal")
    assert "axisLabelVisible: true" in render
    assert "pointer-events: none" not in render or 'el.style.pointerEvents = "none"' in render
    assert "priceScaleGestures" not in render


def test_chart_api_exposes_ownership_helpers():
    src = _src()
    assert "simulatePriceScalePointerDown:" in src
    assert "claimPriceScalePointerDown: claimPriceScalePointerDown" in src
    assert "isPriceScaleInteractionX: isPriceScaleInteractionX" in src


# ---------------------------------------------------------------------------
# JS syntax + extracted ownership-helper behavior (not a browser harness)
# ---------------------------------------------------------------------------


def test_chart_js_syntax():
    if _NODE is None:
        pytest.skip("node missing")
    proc = subprocess.run(
        [_NODE, "--check", str(CHART_JS)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr or proc.stdout


@pytest.mark.skipif(_NODE is None, reason="node missing")
def test_extracted_ownership_helpers_block_scale_originated_drags():
    src = _src()
    helpers = "\n".join(
        [
            _fn_block(src, "isPriceScaleInteractionX"),
            _fn_block(src, "notePriceScaleGesture"),
            _fn_block(src, "isPriceScaleGestureActive"),
            _fn_block(src, "clearPriceScaleGesture"),
            _fn_block(src, "rawChartXYFromEvent"),
            _fn_block(src, "claimPriceScalePointerDown"),
        ]
    )
    script = f"""
const priceScaleGestures = new Map();
function plotInteractionMaxX() {{ return 400; }}
function $(id) {{
  if (id !== "chart") return null;
  return {{ getBoundingClientRect: function () {{ return {{ left: 10, top: 20 }}; }} }};
}}
{helpers}
function assert(cond, msg) {{
  if (!cond) {{ console.error(msg); process.exit(1); }}
}}

assert(isPriceScaleInteractionX(400) === false, "last plot pixel is not scale");
assert(isPriceScaleInteractionX(401) === true, "first scale pixel is scale");
assert(isPriceScaleInteractionX(200) === false, "plot x must not claim");

const scaleEv = {{ clientX: 10 + 420, clientY: 20 + 50, pointerId: 7 }};
assert(claimPriceScalePointerDown(scaleEv) === true, "scale down must claim");
assert(isPriceScaleGestureActive(7) === true, "pointer 7 owned by scale");
assert(isPriceScaleGestureActive(8) === false, "other pointer not owned");
assert(isPriceScaleGestureActive(7) === true, "move into plot must not drop ownership");

const plotEv = {{ clientX: 10 + 200, clientY: 20 + 50, pointerId: 9 }};
assert(claimPriceScalePointerDown(plotEv) === false, "plot down must not claim");
assert(isPriceScaleGestureActive(9) === false, "plot pointer must stay free");

clearPriceScaleGesture(7);
assert(isPriceScaleGestureActive(7) === false, "pointerup clears 7");
claimPriceScalePointerDown(scaleEv);
clearPriceScaleGesture();
assert(isPriceScaleGestureActive() === false, "blur clears all");

const raw = rawChartXYFromEvent(scaleEv);
assert(raw && raw.x === 420, "raw x must not clamp, got " + (raw && raw.x));
assert(isPriceScaleInteractionX(raw.x) === true, "raw scale x classified");
console.log("ok");
"""
    proc = subprocess.run(
        [_NODE, "-e", script],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stdout + "\n" + proc.stderr
    assert "ok" in proc.stdout
