"""P6C — authoritative REAL chart + status price display (original dashboard)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
MJS = REPO / "hedge_line_manager_v1/tools/hlm_separation_p6c_authoritative_real_price_browser_e2e.mjs"
NODE = Path.home() / ".nvm/versions/node/v22.12.0/bin/node"
EVIDENCE = REPO / "hedge_line_manager_v1/reports/recovery_checkpoints/HLM_SEPARATION_P6C_BROWSER_E2E"


@pytest.mark.timeout(700)
def test_p6c_authoritative_real_price_original_dashboard_browser_e2e():
    if not MJS.is_file():
        pytest.skip("P6C browser e2e script missing")
    node = str(NODE) if NODE.is_file() else "node"
    env = os.environ.copy()
    env["HLM_AUDIT_READ_ONLY"] = "1"
    env["HLM_FORBID_LIVE_EXCHANGE_WRITES"] = "1"
    env["HLM_TEST_ALLOW_EXCHANGE_MOCK"] = "1"
    env["HLM_P6C_EVIDENCE_DIR"] = str(EVIDENCE)
    env["HLM_P6C_RUN_COUNT"] = "2"
    env["HLM_P6C_E2E_PORT"] = os.environ.get("HLM_P6C_E2E_PORT", "3385")
    proc = subprocess.run(
        [node, str(MJS)],
        cwd=str(REPO),
        env=env,
        capture_output=True,
        text=True,
        timeout=660,
    )
    if proc.returncode != 0:
        sys.stderr.write(proc.stdout)
        sys.stderr.write(proc.stderr)
    assert "HLM_SEPARATION_P6C_AUTHORITATIVE_REAL_PRICE_BROWSER_E2E_DONE" in proc.stdout
    report_path = EVIDENCE / "p6c_browser_report.json"
    assert report_path.is_file(), "missing p6c_browser_report.json"
    rep = json.loads(report_path.read_text(encoding="utf-8"))
    assert rep.get("verified") is True, rep.get("failures", rep)
    for run in rep.get("runs") or []:
        assert run.get("init", {}).get("pageUrl") == "/live-charts/research"
        assert run.get("lifecycle", {}).get("start_via") == "ui_click"
        p6c = run.get("p6c") or {}
        assert p6c.get("f15a", {}).get("chart_overlay_confirmed_not_drawing") is True
        assert p6c.get("f15b", {}).get("dom_list_nonempty") is True
        assert p6c.get("f15b", {}).get("api_dual_price") is True
        assert p6c.get("f15b", {}).get("dom_dual_price") is True
        assert p6c.get("position", {}).get("ok") is True
        assert p6c.get("start_locked") is True
        assert run.get("pass") is True
    assert proc.returncode == 0