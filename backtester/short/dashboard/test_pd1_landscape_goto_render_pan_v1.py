"""Phase 6XT — GO TO rendering / panning repair (deterministic, short timeouts)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

DASHBOARD_ROOT = Path(__file__).resolve().parent
if str(DASHBOARD_ROOT) not in sys.path:
    sys.path.insert(0, str(DASHBOARD_ROOT))

POOLS_ROOT = Path("/home/telgenbuescher/projects/pools+ob+delta_bot")
if str(POOLS_ROOT) not in sys.path:
    sys.path.insert(0, str(POOLS_ROOT))

REPLAY_JS = (
    DASHBOARD_ROOT
    / "research_charts/live_micro_lld_v2_ch_test/historical_json_import"
    / "phase6xt_7d_context/pd1_landscape_replay_viewer.js"
)
VIEWER_REPLAY = (
    POOLS_ROOT
    / "logs/historical_import/overnight_2026/phase6xt_pd1_landscape_replay_v1/viewer/replay.js"
)


def test_replay_js_contract_goto_pan_fixes():
    text = REPLAY_JS.read_text(encoding="utf-8")
    assert "pricesCoverRange" in text
    assert "timePanLoHi" in text
    assert "Keine Candlesticks im sichtbaren Fenster" in text
    assert "window.addEventListener(\"mousemove\"" in text
    assert "dataCommitEpoch" in text
    assert "beginDataCommitEpoch" in text
    assert "windowFetchSeq" not in text
    deployed = VIEWER_REPLAY.read_text(encoding="utf-8")
    assert "pricesCoverRange" in deployed
    assert 'REPLAY_GEN = "phase6xt_axis_density_render_v1"' in deployed
    assert _sha256(REPLAY_JS) == _sha256(VIEWER_REPLAY)


def _sha256(path: Path) -> str:
    import hashlib

    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.mark.timeout(60)
def test_september_window_has_candles():
    from pd1_landscape_viewer_v1.historical_window_v1 import build_landscape_window

    data = build_landscape_window("2026-09-14T21:45:00Z", "2026-09-15T05:45:00Z")
    prices = data["prices"]
    assert len(prices) >= 12
    closes = [p["c"] for p in prices]
    assert min(closes) >= 0.08
    assert max(closes) <= 0.09
