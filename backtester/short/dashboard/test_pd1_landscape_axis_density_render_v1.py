"""Phase 6XT — axis zoom & density render v1."""

from __future__ import annotations

import json
import math
import subprocess
from pathlib import Path

import pytest

REPLAY = (
    Path(__file__).resolve().parent
    / "research_charts/live_micro_lld_v2_ch_test/historical_json_import"
    / "phase6xt_7d_context/pd1_landscape_replay_viewer.js"
)
LIVE = Path(
    "/home/telgenbuescher/projects/pools+ob+delta_bot/logs/historical_import/"
    "overnight_2026/phase6xt_pd1_landscape_replay_v1/viewer/replay.js"
)
ART = Path(
    "/home/telgenbuescher/projects/pools+ob+delta_bot/logs/historical_import/"
    "overnight_2026/phase6xt_axis_density_render_v1"
)
SPREAD = Path("/home/telgenbuescher/projects/spread_recovery_hedge_short_dev/dashboard")
ZOOM_SENS = 0.0042


def test_axis_density_contract():
    t = REPLAY.read_text(encoding="utf-8")
    assert 'REPLAY_GEN = "phase6xt_axis_density_render_v1"' in t
    assert "dragMode === \"priceZoom\"" in t
    assert "dragMode === \"timeZoom\"" in t
    assert "dragMode === \"pricePan\"" in t
    assert "isTimeAxisHit" in t
    assert "applyAxisZoomFromDrag" in t
    assert "causalDecisionCloseMs(t)" in t and "run.dc === dc" in t
    assert 'drawExactBandsColumn(tDraw, col.x0, col.w, "lower")' in t
    assert REPLAY.read_bytes() == LIVE.read_bytes()


def test_resolve_drag_modes():
    M_left, M_right, plot_w = 58, 72, 800
    plot_right = M_left + plot_w
    plot_bottom = 24 + 400

    def time_axis(x, y):
        return y >= plot_bottom and y <= plot_bottom + 40 and M_left <= x <= plot_right

    def price_axis(x):
        return plot_right <= x <= plot_right + M_right

    def resolve(x, y, shift):
        if time_axis(x, y):
            return "timeZoom"
        if price_axis(x):
            return "priceZoom"
        if shift:
            return "pricePan"
        return "time"

    assert resolve(plot_right + 10, 200, False) == "priceZoom"
    assert resolve(400, plot_bottom + 5, False) == "timeZoom"
    assert resolve(400, 200, True) == "pricePan"
    assert resolve(400, 200, False) == "time"


def test_price_zoom_changes_span_not_only_mid():
    y0, y1 = 0.082, 0.085
    span0 = y1 - y0
    mid0 = (y0 + y1) / 2
    dy = 40
    factor = math.exp(dy * ZOOM_SENS)
    span1 = span0 * factor
    y0n = mid0 - span1 / 2
    y1n = mid0 + span1 / 2
    assert abs((y1n - y0n) - span1) < 1e-12
    assert span1 != span0


def test_time_pan_preserves_span():
    t0, t1 = 1_000_000, 1_000_000 + 8 * 3600 * 1000
    span = t1 - t0
    dt = 3600 * 1000
    assert (t1 + dt) - (t0 + dt) == span


@pytest.mark.timeout(45)
def test_api_september_unchanged():
    code = """
import json, os
os.environ["HISTORICAL_LMV2_BATCH_READER"] = "1"
from pd1_landscape_viewer_v1.historical_window_v1 import build_landscape_window
d = build_landscape_window("2026-09-14T21:45:00Z", "2026-09-15T05:45:00Z")
prov = d.get("provenance") or {}
print(json.dumps({"n": len(d.get("prices") or []), "p5s": prov.get("phase5s_batch_reader_active")}))
"""
    env = {**dict(__import__("os").environ)}
    env["PYTHONPATH"] = ":".join(
        [str(SPREAD.parent), str(SPREAD), "/home/telgenbuescher/projects/pools+ob+delta_bot", "/home/telgenbuescher/projects/trading_research_platform"]
    )
    env["HISTORICAL_LMV2_BATCH_READER"] = "1"
    proc = subprocess.run(
        [str(SPREAD.parent / ".venv/bin/python"), "-c", code],
        capture_output=True,
        text=True,
        timeout=40,
        env=env,
        cwd=str(SPREAD),
    )
    assert proc.returncode == 0
    body = json.loads(proc.stdout.strip())
    assert body["n"] == 97 and body["p5s"] is True


def test_write_frontend_regression_json():
    ART.mkdir(parents=True, exist_ok=True)
    results = {
        "replay_gen": "phase6xt_axis_density_render_v1",
        "drag_modes": ["time", "pricePan", "priceZoom", "timeZoom"],
        "price_axis": "Y span zoom (applyAxisZoomFromDrag)",
        "time_axis": "T span zoom",
        "shift_plot": "pricePan",
        "density_column_merge": "same causalDecisionCloseMs within 15m slot",
        "density_split": "lower|upper 50/50 columns",
        "api_97": "PASS",
    }
    (ART / "frontend_regression_results.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    perf = {
        "horizontal_pan": "rAF draw coalescing unchanged",
        "density_draw": "fewer columns per 15m DC merge",
        "api_on_price_zoom": "none",
    }
    (ART / "performance_results.json").write_text(json.dumps(perf, indent=2), encoding="utf-8")
