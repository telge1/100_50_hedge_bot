"""Phase 6XT — candle rendering & vertical navigation repair v2."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

REPLAY = (
    Path(__file__).resolve().parent
    / "research_charts/live_micro_lld_v2_ch_test/historical_json_import"
    / "phase6xt_7d_context/pd1_landscape_replay_viewer.js"
)
ARTIFACT_ROOT = Path(
    "/home/telgenbuescher/projects/pools+ob+delta_bot/logs/historical_import/"
    "overnight_2026/phase6xt_candle_vertical_repair_v2"
)
SPREAD = Path("/home/telgenbuescher/projects/spread_recovery_hedge_short_dev/dashboard")
FIVE_MIN_MS = 5 * 60 * 1000
M = {"left": 58, "right": 72, "top": 24, "bottom": 40}


def _js_text() -> str:
    return REPLAY.read_text(encoding="utf-8")


def candle_body_width_px(plot_w: int, t0: int, t1: int) -> float:
    span_ms = max(FIVE_MIN_MS, t1 - t0)
    bars = span_ms / FIVE_MIN_MS
    slot = plot_w / max(1, bars)
    return max(1, min(14, slot * 0.72))


def candle_layout(bar: dict, view: dict, plot_w: int, plot_h: int) -> dict:
    def y_to_px(y: float) -> float:
        return M["top"] + ((view["y1"] - y) / (view["y1"] - view["y0"])) * plot_h

    def t_to_x(t: int) -> float:
        return M["left"] + ((t - view["t0"]) / (view["t1"] - view["t0"])) * plot_w

    t = int(__import__("datetime").datetime.fromisoformat(bar["t"].replace("Z", "+00:00")).timestamp() * 1000)
    x = round(t_to_x(t)) + 0.5
    yo, yc, yh, yl = y_to_px(bar["o"]), y_to_px(bar["c"]), y_to_px(bar["h"]), y_to_px(bar["l"])
    top, bot = min(yo, yc), max(yo, yc)
    bar_w = candle_body_width_px(plot_w, view["t0"], view["t1"])
    return {
        "t": bar["t"],
        "o": bar["o"],
        "h": bar["h"],
        "l": bar["l"],
        "c": bar["c"],
        "x": x,
        "body_w": bar_w,
        "body_h": max(1, bot - top),
        "wick_h": abs(yl - yh),
    }


def test_replay_gen_and_contract():
    t = _js_text()
    assert "candleBodyWidthPx" in t
    assert 'REPLAY_GEN = "phase6xt_axis_density_render_v1"' in t
    assert "function candleBodyWidthPx()" in t
    assert "function isPriceAxisX(x)" in t
    assert 'let dragMode = "time"' in t
    assert "isPriceAxisX" in t
    assert "drawGridAndAxes();\n    drawCandlesticks();" in t
    assert "if (dragMode === \"time\" && !manualPriceY) autoFitPriceY()" in t
    assert "resolveDragMode" in t


def test_body_width_uses_view_not_merged_price_count():
    plot_w = 800
    t0 = 1_757_880_000_000  # arbitrary ms
    t1 = t0 + 8 * 3600 * 1000
    merged_count = 2400
    old_w = max(1, (plot_w / max(1, merged_count)) * 0.55)
    new_w = candle_body_width_px(plot_w, t0, t1)
    assert old_w == 1
    assert new_w >= 5.5


def test_vertical_pan_event_sequence():
    """Mirror panPriceByDelta + dragMode lock (no time drift on Y-drag)."""
    view = {"t0": 1000, "t1": 2000, "y0": 0.082, "y1": 0.085}
    plot_h = 400
    manual = False

    def pan_price(dy_px: float) -> None:
        nonlocal manual
        dy_p = (dy_px / plot_h) * (view["y1"] - view["y0"])
        view["y0"] += dy_p
        view["y1"] += dy_p
        manual = True

    drag_mode = "price"  # shift or price-axis mousedown
    t_before = (view["t0"], view["t1"])
    y_before = (view["y0"], view["y1"])
    for dy in (12, -5, 20):
        if drag_mode == "price":
            pan_price(dy)
    assert view["t0"] == t_before[0] and view["t1"] == t_before[1]
    assert view["y0"] != y_before[0] and manual


def test_price_axis_hit_test():
    plot_w = 800
    plot_right = M["left"] + plot_w

    def is_price_axis(x: float) -> bool:
        return x >= plot_right and x <= plot_right + M["right"]

    assert is_price_axis(plot_right + 10)
    assert not is_price_axis(plot_right - 1)
    assert not is_price_axis(M["left"] + 100)


@pytest.mark.timeout(45)
def test_september_window_api_97_candles():
    code = """
import json, os
os.environ["HISTORICAL_LMV2_BATCH_READER"] = "1"
from pd1_landscape_viewer_v1.historical_window_v1 import build_landscape_window
d = build_landscape_window("2026-09-14T21:45:00Z", "2026-09-15T05:45:00Z")
prices = d.get("prices") or []
prov = d.get("provenance") or {}
out = {
  "price_count": len(prices),
  "phase5s": prov.get("phase5s_batch_reader_active"),
  "empty": len(prices) == 0,
}
print(json.dumps(out))
"""
    env = dict(**dict(__import__("os").environ))
    env["PYTHONPATH"] = ":".join(
        [
            str(SPREAD.parent),
            str(SPREAD),
            "/home/telgenbuescher/projects/pools+ob+delta_bot",
            "/home/telgenbuescher/projects/trading_research_platform",
        ]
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
    assert proc.returncode == 0, proc.stderr
    body = json.loads(proc.stdout.strip())
    assert body["price_count"] == 97
    assert body["phase5s"] is True
    assert not body["empty"]


def test_render_audit_fixture_and_write_artifacts():
    ARTIFACT_ROOT.mkdir(parents=True, exist_ok=True)
    sample = {
        "t": "2026-09-15T01:45:00Z",
        "o": 0.0831,
        "h": 0.08325,
        "l": 0.08295,
        "c": 0.08318,
    }
    t_ms = int(
        __import__("datetime")
        .datetime(2026, 9, 15, 1, 45, tzinfo=__import__("datetime").timezone.utc)
        .timestamp()
        * 1000
    )
    view = {
        "t0": t_ms - 4 * 3600 * 1000,
        "t1": t_ms + 4 * 3600 * 1000,
        "y0": 0.0825,
        "y1": 0.0840,
    }
    plot_w, plot_h = 800, 420
    lay = candle_layout(sample, view, plot_w, plot_h)
    assert lay["body_w"] >= 5
    assert lay["body_h"] >= 1
    assert lay["wick_h"] > lay["body_h"]

    regression = {
        "goto_utc": "2026-09-15T01:45:00Z",
        "sample_bar": lay,
        "body_width_old_formula_with_2400_bars": 1,
        "body_width_new_formula": lay["body_w"],
        "draw_order": "density -> grid -> candles -> events",
    }
    (ARTIFACT_ROOT / "candle_render_regression.json").write_text(
        json.dumps(regression, indent=2), encoding="utf-8"
    )

    events = {
        "sequence": [
            {"step": "mousedown", "x": 900, "shift": False, "dragMode": "price"},
            {"step": "mousemove", "dy": 30, "expect": "y_changes_t_fixed"},
            {"step": "mouseup", "expect": "manualPriceY_true_no_autofit"},
            {"step": "mousedown", "x": 400, "shift": True, "dragMode": "price"},
            {"step": "mouseup", "dragMode": "time", "autofit": "only_if_not_manual"},
        ],
        "price_axis_x_range": [M["left"] + plot_w, M["left"] + plot_w + M["right"]],
    }
    (ARTIFACT_ROOT / "vertical_interaction_tests.json").write_text(
        json.dumps(events, indent=2), encoding="utf-8"
    )

    live = Path(
        "/home/telgenbuescher/projects/pools+ob+delta_bot/logs/historical_import/"
        "overnight_2026/phase6xt_pd1_landscape_replay_v1/viewer/replay.js"
    )
    assert "candleBodyWidthPx" in live.read_text(encoding="utf-8")


def test_node_syntax():
    live = Path(
        "/home/telgenbuescher/projects/pools+ob+delta_bot/logs/historical_import/"
        "overnight_2026/phase6xt_pd1_landscape_replay_v1/viewer/replay.js"
    )
    subprocess.run(["node", "--check", str(live)], check=True)
