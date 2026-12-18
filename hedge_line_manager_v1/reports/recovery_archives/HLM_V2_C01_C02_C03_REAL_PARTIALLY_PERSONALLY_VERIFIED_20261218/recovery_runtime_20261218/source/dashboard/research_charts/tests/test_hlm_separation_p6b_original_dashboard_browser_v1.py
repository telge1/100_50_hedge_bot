"""P6B — original research_charts.html browser integration (isolated fake exchange)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
MJS = REPO / "hedge_line_manager_v1/tools/hlm_separation_p6b_original_dashboard_browser_e2e.mjs"
NODE = Path.home() / ".nvm/versions/node/v22.12.0/bin/node"
EVIDENCE = REPO / "hedge_line_manager_v1/reports/recovery_checkpoints/HLM_SEPARATION_P6B_BROWSER_E2E"


@pytest.mark.timeout(600)
def test_p6b_original_dashboard_browser_fake_exchange_e2e():
    if not MJS.is_file():
        pytest.skip("P6B browser e2e script missing")
    node = str(NODE) if NODE.is_file() else "node"
    env = os.environ.copy()
    env["HLM_AUDIT_READ_ONLY"] = "1"
    env["HLM_FORBID_LIVE_EXCHANGE_WRITES"] = "1"
    env["HLM_TEST_ALLOW_EXCHANGE_MOCK"] = "1"
    env["HLM_P6B_EVIDENCE_DIR"] = str(EVIDENCE)
    env["HLM_P6B_RUN_COUNT"] = "2"
    env["HLM_P6B_E2E_PORT"] = os.environ.get("HLM_P6B_E2E_PORT", "3375")
    proc = subprocess.run(
        [node, str(MJS)],
        cwd=str(REPO),
        env=env,
        capture_output=True,
        text=True,
        timeout=560,
    )
    if proc.returncode != 0:
        sys.stderr.write(proc.stdout)
        sys.stderr.write(proc.stderr)
    assert "HLM_SEPARATION_P6B_ORIGINAL_DASHBOARD_BROWSER_E2E_DONE" in proc.stdout
    report_path = EVIDENCE / "p6b_browser_report.json"
    assert report_path.is_file(), "missing p6b_browser_report.json"
    rep = json.loads(report_path.read_text(encoding="utf-8"))
    assert rep.get("verified") is True, rep.get("failures", rep)
    for run in rep.get("runs") or []:
        assert run.get("init", {}).get("pageUrl") == "/live-charts/research"
        assert run.get("init", {}).get("hasShellMarker") is False
        assert run.get("tabs", {}).get("sim_assign_lane") == "sim"
        assert run.get("lifecycle", {}).get("prep_mode") == "full_hedge"
        assert run.get("lifecycle", {}).get("start_via") == "ui_click", run.get("lifecycle")
        assert (run.get("lifecycle", {}).get("start_trace") or {}).get("dispatched") is True
    assert proc.returncode == 0


def test_p6b_harness_original_dashboard_contract():
    harness = REPO / "dashboard/research_charts/scripts/hlm_p6b_original_dashboard_harness_v1.py"
    parent = REPO / "dashboard/research_charts/scripts/hlm_p5_production_chart_failure_harness_v1.py"
    assert harness.is_file()
    text = parent.read_text(encoding="utf-8")
    assert "HLM_E2E_P6B_ORIGINAL_DASHBOARD" in text
    assert "build_router" in text
    assert "hlm_p6b_original_dashboard" in text