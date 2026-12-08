"""P6 — productive dashboard browser + fake-exchange lifecycle (isolated harness)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
MJS = REPO / "hedge_line_manager_v1/tools/hlm_separation_p6_productive_browser_e2e.mjs"
NODE = Path.home() / ".nvm/versions/node/v22.12.0/bin/node"
EVIDENCE = REPO / "hedge_line_manager_v1/reports/recovery_checkpoints/HLM_SEPARATION_P6_BROWSER_E2E"


@pytest.mark.timeout(420)
def test_p6_productive_browser_fake_exchange_e2e():
    if not MJS.is_file():
        pytest.skip("P6 browser e2e script missing")
    node = str(NODE) if NODE.is_file() else "node"
    env = os.environ.copy()
    env["HLM_AUDIT_READ_ONLY"] = "1"
    env["HLM_FORBID_LIVE_EXCHANGE_WRITES"] = "1"
    env["HLM_TEST_ALLOW_EXCHANGE_MOCK"] = "1"
    env["HLM_LIVE_PREVIEW_ENABLED"] = "1"
    env["HLM_SIM_ENABLED"] = "1"
    env["HLM_P6_EVIDENCE_DIR"] = str(EVIDENCE)
    proc = subprocess.run(
        [node, str(MJS)],
        cwd=str(REPO),
        env=env,
        capture_output=True,
        text=True,
        timeout=400,
    )
    if proc.returncode != 0:
        sys.stderr.write(proc.stdout)
        sys.stderr.write(proc.stderr)
    assert "HLM_SEPARATION_P6_PRODUCTIVE_BROWSER_E2E_DONE" in proc.stdout
    report_path = EVIDENCE / "p6_browser_report.json"
    if report_path.is_file():
        rep = json.loads(report_path.read_text(encoding="utf-8"))
        assert rep.get("mandatory_browser_gates_pass") is True, rep.get("failures", rep)
    else:
        pytest.fail("missing p6_browser_report.json")
    assert proc.returncode == 0


def test_p6_harness_isolation_proof_contract():
    """Lightweight: P6 shell route exists when env flag set (import health shape from prior run artifact optional)."""
    harness = REPO / "dashboard/research_charts/scripts/hlm_p5_production_chart_failure_harness_v1.py"
    assert harness.is_file()
    text = harness.read_text(encoding="utf-8")
    assert "HLM_E2E_P6_SEPARATION" in text
    assert "p6-separation-workflow" in text
    assert "isolation-proof" in text