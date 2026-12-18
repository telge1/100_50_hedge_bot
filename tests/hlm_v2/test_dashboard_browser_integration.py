"""Phase 4b.4 — dashboard browser ↔ trading_box_v2 (isolated harness)."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
MJS = REPO / "hedge_line_manager_v1/tools/e2e-node/hlm_v2_dashboard_browser_integration_e2e.mjs"
HARNESS = REPO / "dashboard/research_charts/scripts/hlm_cols_v1_simple_browser_harness_v1.py"
E2E_NODE = REPO / "hedge_line_manager_v1/tools/e2e-node/node_modules"


PAINT_STEP = REPO / "hedge_line_manager_v1/tools/e2e-node/hlm_v2_dashboard_browser_paint_step_e2e.mjs"


@pytest.mark.timeout(65)
def test_v2_dashboard_browser_paint_step_e2e():
    """Targeted compact-panel trading_box_v2 paint (60s budget)."""
    if not PAINT_STEP.is_file() or not HARNESS.is_file():
        pytest.skip("paint step e2e assets missing")
    if not (E2E_NODE / "playwright").is_dir():
        pytest.skip("playwright not installed — run npm install in hedge_line_manager_v1/tools/e2e-node")
    env = os.environ.copy()
    env["HLM_AUDIT_READ_ONLY"] = "1"
    env["HLM_FORBID_LIVE_EXCHANGE_WRITES"] = "1"
    pools = os.environ.get("POOLS_OB_DELTA_BOT_ROOT") or "/home/telgenbuescher/projects/pools+ob+delta_bot"
    env["POOLS_OB_DELTA_BOT_ROOT"] = pools
    env["HLM_V2_DASHBOARD_E2E_PORT"] = os.environ.get("HLM_V2_DASHBOARD_E2E_PORT", "3225")
    e2e_cwd = REPO / "hedge_line_manager_v1/tools/e2e-node"
    proc = subprocess.run(
        ["node", str(PAINT_STEP)],
        cwd=str(e2e_cwd),
        env=env,
        capture_output=True,
        text=True,
        timeout=62,
    )
    if proc.returncode != 0:
        sys.stderr.write(proc.stdout)
        sys.stderr.write(proc.stderr)
    assert proc.returncode == 0, (proc.stderr or proc.stdout)[-3000:]
    assert '"pass":true' in proc.stdout.replace(" ", "")


@pytest.mark.timeout(120)
def test_v2_dashboard_browser_integration_e2e():
    if not MJS.is_file() or not HARNESS.is_file():
        pytest.skip("v2 dashboard e2e assets missing")
    if not (E2E_NODE / "playwright").is_dir():
        pytest.skip("playwright not installed — run npm install in hedge_line_manager_v1/tools/e2e-node")
    env = os.environ.copy()
    env["NODE_PATH"] = str(E2E_NODE) + os.pathsep + env.get("NODE_PATH", "")
    env["HLM_AUDIT_READ_ONLY"] = "1"
    env["HLM_FORBID_LIVE_EXCHANGE_WRITES"] = "1"
    pools = os.environ.get("POOLS_OB_DELTA_BOT_ROOT") or "/home/telgenbuescher/projects/pools+ob+delta_bot"
    env["POOLS_OB_DELTA_BOT_ROOT"] = pools
    env["HLM_V2_DASHBOARD_E2E_PORT"] = os.environ.get("HLM_V2_DASHBOARD_E2E_PORT", "3224")
    e2e_cwd = REPO / "hedge_line_manager_v1/tools/e2e-node"
    proc = subprocess.run(
        ["node", str(MJS)],
        cwd=str(e2e_cwd),
        env=env,
        capture_output=True,
        text=True,
        timeout=280,
    )
    if proc.returncode != 0:
        sys.stderr.write(proc.stdout)
        sys.stderr.write(proc.stderr)
    assert proc.returncode == 0, (proc.stderr or proc.stdout)[-3000:]
    assert '"pass":true' in proc.stdout.replace(" ", "")


def test_operator_panel_v2_attachment_when_integration_enabled(monkeypatch):
    monkeypatch.setenv("HLM_V2_CHART_LINE_DASHBOARD_INTEGRATION", "1")
    from dashboard.research_charts.hlm_v2_chart_line_dashboard_integration_v1 import (
        attach_operator_panel_v2_payload,
        dashboard_chart_api_integration_enabled,
    )

    assert dashboard_chart_api_integration_enabled()
    out = {
        "mode": "DRAFT",
        "position": {"long_size": "0"},
        "pnl": {"break_even": "0.055"},
        "hedge_panel_status": {"primary_label": "Hedge idle"},
    }
    attach_operator_panel_v2_payload(out)
    assert out["operator_panel_v2"]["authority"] == "hlm_status"
    assert out["operator_panel_v2"]["pnl"]["break_even"] == "0.055"