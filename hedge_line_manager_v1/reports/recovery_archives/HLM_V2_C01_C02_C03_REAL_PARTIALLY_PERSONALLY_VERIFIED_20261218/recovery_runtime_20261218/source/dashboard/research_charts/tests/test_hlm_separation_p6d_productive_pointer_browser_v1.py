"""P6D — productive REAL pointer + native amend (original dashboard)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
MJS = REPO / "hedge_line_manager_v1/tools/hlm_separation_p6d_productive_pointer_browser_e2e.mjs"
NODE = Path.home() / ".nvm/versions/node/v22.12.0/bin/node"
EVIDENCE = REPO / "hedge_line_manager_v1/reports/recovery_checkpoints/HLM_SEPARATION_P6D_BROWSER_E2E"


@pytest.mark.timeout(700)
def test_p6d_productive_real_pointer_native_amend_original_dashboard_browser_e2e():
    if not MJS.is_file():
        pytest.skip("P6D browser e2e script missing")
    node = str(NODE) if NODE.is_file() else "node"
    env = os.environ.copy()
    env["HLM_AUDIT_READ_ONLY"] = "1"
    env["HLM_FORBID_LIVE_EXCHANGE_WRITES"] = "1"
    env["HLM_TEST_ALLOW_EXCHANGE_MOCK"] = "1"
    env["HLM_P6D_EVIDENCE_DIR"] = str(EVIDENCE)
    env["HLM_P6D_RUN_COUNT"] = "2"
    env["HLM_P6D_E2E_PORT"] = os.environ.get("HLM_P6D_E2E_PORT", "3330")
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
    assert "HLM_SEPARATION_P6D_PRODUCTIVE_REAL_POINTER_NATIVE_AMEND_BROWSER_E2E_DONE" in proc.stdout
    report_path = EVIDENCE / "p6d_browser_report.json"
    assert report_path.is_file(), "missing p6d_browser_report.json"
    rep = json.loads(report_path.read_text(encoding="utf-8"))
    assert rep.get("verified") is True, rep.get("failures", rep)
    assert len(rep.get("runs") or []) >= 2
    for run in rep.get("runs") or []:
        assert run.get("lifecycle", {}).get("start_via") == "ui_click"
        p6d = run.get("p6d") or {}
        assert p6d.get("pass") is True, p6d.get("failures")
        failed_steps = [s for s in (p6d.get("steps") or []) if s.get("ok") is False]
        assert not failed_steps, failed_steps
        assert run.get("pass") is True
    assert proc.returncode == 0