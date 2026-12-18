"""P6E — two independent full browser acceptance runs (mandatory gates)."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
MJS = REPO / "hedge_line_manager_v1/tools/hlm_separation_p6e_full_acceptance_browser_e2e.mjs"
EVIDENCE = (
    REPO
    / "hedge_line_manager_v1/reports/recovery_checkpoints/HLM_SEPARATION_P6E_FULL_BROWSER_E2E"
)


@pytest.mark.timeout(900)
def test_p6e_full_acceptance_browser_two_runs():
    if not MJS.is_file():
        pytest.skip("full browser mjs missing")
    env = os.environ.copy()
    pools = Path(os.environ.get("POOLS_OB_DELTA_BOT_ROOT", str(REPO.parent / "pools+ob+delta_bot")))
    env["POOLS_OB_DELTA_BOT_ROOT"] = str(pools)
    env["HLM_P6E_RUN_COUNT"] = "2"
    env["HLM_P6E_FULL_EVIDENCE_DIR"] = str(EVIDENCE)
    proc = subprocess.run(
        ["node", str(MJS)],
        cwd=str(REPO),
        env=env,
        capture_output=True,
        text=True,
        timeout=840,
    )
    report_path = EVIDENCE / "p6e_full_browser_report.json"
    if proc.stdout:
        EVIDENCE.mkdir(parents=True, exist_ok=True)
        (EVIDENCE / "p6e_full_browser_stdout.txt").write_text(proc.stdout + proc.stderr, encoding="utf-8")
    assert proc.returncode == 0, proc.stderr[-2500:] + proc.stdout[-2500:]
    assert report_path.is_file(), "missing p6e_full_browser_report.json"
    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert report.get("verified") is True, report