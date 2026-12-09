"""P6E — browser lifecycle scenarios A/B on original dashboard harness."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
MJS = REPO / "hedge_line_manager_v1/tools/hlm_separation_p6e_complete_trade_lifecycle_browser_e2e.mjs"
NODE = Path.home() / ".nvm/versions/node/v22.12.0/bin/node"
EVIDENCE = REPO / "hedge_line_manager_v1/reports/recovery_checkpoints/HLM_SEPARATION_P6E_BROWSER_E2E"


@pytest.mark.timeout(900)
def test_p6e_complete_trade_lifecycle_browser_scenarios_a_b():
    if not MJS.is_file():
        pytest.skip("P6E browser e2e script missing")
    node = str(NODE) if NODE.is_file() else "node"
    env = os.environ.copy()
    env["HLM_E2E_PYTHON"] = str(REPO / "dashboard/.venv_test/bin/python3")
    env["HLM_AUDIT_READ_ONLY"] = "1"
    env["HLM_FORBID_LIVE_EXCHANGE_WRITES"] = "1"
    env["HLM_TEST_ALLOW_EXCHANGE_MOCK"] = "1"
    env["HLM_P6E_EVIDENCE_DIR"] = str(EVIDENCE)
    env["POOLS_OB_DELTA_BOT_ROOT"] = os.environ.get(
        "POOLS_OB_DELTA_BOT_ROOT",
        str(REPO.parent / "pools+ob+delta_bot"),
    )
    proc = subprocess.run(
        [node, str(MJS)],
        cwd=str(REPO),
        env=env,
        capture_output=True,
        text=True,
        timeout=860,
    )
    if proc.returncode != 0:
        sys.stderr.write(proc.stdout)
        sys.stderr.write(proc.stderr)
    assert "HLM_SEPARATION_P6E_COMPLETE_TRADE_LIFECYCLE_BROWSER_E2E_DONE" in proc.stdout
    report_path = EVIDENCE / "p6e_browser_report.json"
    assert report_path.is_file(), "missing p6e_browser_report.json"
    rep = json.loads(report_path.read_text(encoding="utf-8"))
    assert rep.get("verified") is True, rep
    assert proc.returncode == 0