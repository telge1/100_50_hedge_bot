"""Realtime HLM drag price display in trading box (static + browser E2E)."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest
from shutil import which

DASHBOARD_ROOT = Path(__file__).resolve().parents[2]
REPO = DASHBOARD_ROOT.parent
CHART_JS = DASHBOARD_ROOT / "static/research_trp/chart.js"
HLM_JS = DASHBOARD_ROOT / "static/js/research/hlm_hedge_manager_v1.js"
RC_JS = DASHBOARD_ROOT / "static/js/research/research_charts.js"
MJS = REPO / "hedge_line_manager_v1/tools/hlm_realtime_drag_price_display_browser_e2e.mjs"
_NODE = which("node")


def test_chart_emits_drag_move_for_trading_lines():
    text = CHART_JS.read_text(encoding="utf-8")
    assert "type: \"drag_move\"" in text
    assert "hlmTradingDragRoleFromPayload" in text
    assert "emitHlmTradingDragMove" in text


def test_hlm_manager_exposes_live_drag_api():
    text = HLM_JS.read_text(encoding="utf-8")
    for needle in (
        "updateLiveDragPriceDisplay",
        "setLiveDragPending",
        "rejectLiveDragPriceDisplay",
        "Hedge-Trigger muss unter dem aktuellen Last Price liegen.",
        "isLiveDragUiLockActive",
    ):
        assert needle in text


def test_research_charts_handles_drag_move_without_http():
    text = RC_JS.read_text(encoding="utf-8")
    assert 'data.type === "drag_move"' in text
    assert "maybeBeginHlmLiveDragPending" in text
    assert "hlmRejectLiveDrag" in text


@pytest.mark.skipif(not MJS.is_file(), reason="e2e script missing")
@pytest.mark.skipif(_NODE is None, reason="node missing")
def test_browser_realtime_drag_price_display_e2e():
    node = os.environ.get("HLM_E2E_NODE") or _NODE or "node"
    proc = subprocess.run(
        [node, str(MJS)],
        cwd=str(REPO),
        env={**os.environ, "HLM_FORBID_LIVE_EXCHANGE_WRITES": "1"},
        capture_output=True,
        text=True,
        timeout=150,
        check=False,
    )
    if proc.returncode != 0:
        raise AssertionError(proc.stdout + "\n" + proc.stderr)