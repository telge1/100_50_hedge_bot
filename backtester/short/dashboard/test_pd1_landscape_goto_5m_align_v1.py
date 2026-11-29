"""GO TO failure evidence: 5m grid alignment (landscape window API)."""

from __future__ import annotations

import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

DASHBOARD_ROOT = Path(__file__).resolve().parent
SPREAD = Path("/home/telgenbuescher/projects/spread_recovery_hedge_short_dev/dashboard")
REPLAY = (
    DASHBOARD_ROOT
    / "research_charts/live_micro_lld_v2_ch_test/historical_json_import"
    / "phase6xt_7d_context/pd1_landscape_replay_viewer.js"
)


@pytest.mark.timeout(45)
def test_misaligned_72h_window_returns_zero_prices():
    code = """
from datetime import datetime, timezone, timedelta
from pd1_landscape_viewer_v1.historical_window_v1 import build_landscape_window
t = datetime(2026, 9, 15, 1, 45, tzinfo=timezone.utc)
half = (72 * 12 - 1) * 300 // 2
f = (t - timedelta(seconds=half)).strftime('%Y-%m-%dT%H:%M:%SZ')
to = (t + timedelta(seconds=half)).strftime('%Y-%m-%dT%H:%M:%SZ')
d = build_landscape_window(f, to)
assert len(d['prices']) == 0, 'misaligned window must reproduce empty candles'
"""
    env = _env()
    subprocess.run([sys.executable, "-c", code], cwd=str(SPREAD), env=env, check=True, timeout=40)


@pytest.mark.timeout(45)
def test_research_goto_8h_aligned_window_has_prices():
    code = """
from datetime import datetime, timezone, timedelta
from pd1_landscape_viewer_v1.historical_window_v1 import build_landscape_window
t = datetime(2026, 9, 15, 1, 45, tzinfo=timezone.utc)
f = (t - timedelta(hours=4)).strftime('%Y-%m-%dT%H:%M:%SZ')
to = (t + timedelta(hours=4)).strftime('%Y-%m-%dT%H:%M:%SZ')
d = build_landscape_window(f, to)
assert len(d['prices']) >= 90
"""
    env = _env()
    subprocess.run([sys.executable, "-c", code], cwd=str(SPREAD), env=env, check=True, timeout=40)


def test_replay_uses_goto_load_window_and_snap():
    text = REPLAY.read_text(encoding="utf-8")
    assert "snapMsTo5mFloor" in text
    assert "gotoWindowForMs(tMs)" in text
    assert "halfExport" not in text
    assert 'REPLAY_GEN = "phase6xt_axis_density_render_v1"' in text


def _env():
    pools = Path("/home/telgenbuescher/projects/pools+ob+delta_bot")
    return {
        **dict(__import__("os").environ),
        "HISTORICAL_LMV2_BATCH_READER": "1",
        "PYTHONPATH": ":".join(
            [
                str(SPREAD.parent),
                str(SPREAD),
                str(pools),
                str(pools / "backtester/short/dashboard"),
                "/home/telgenbuescher/projects/trading_research_platform",
            ]
        ),
    }
