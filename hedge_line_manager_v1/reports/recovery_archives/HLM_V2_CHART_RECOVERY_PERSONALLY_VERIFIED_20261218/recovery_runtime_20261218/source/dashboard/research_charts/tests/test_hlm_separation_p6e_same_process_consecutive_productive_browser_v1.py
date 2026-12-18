"""P6E §6 productive consecutive REAL trades — no harness-only state repair between trades."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
MJS = REPO / "hedge_line_manager_v1/tools/hlm_separation_p6e_same_process_consecutive_productive_browser_e2e.mjs"
EV = REPO / "hedge_line_manager_v1/reports/recovery_checkpoints/HLM_SEPARATION_P6E_SAME_PROCESS_CONSECUTIVE_PRODUCTIVE"


@pytest.mark.timeout(1200)
def test_p6e_same_process_consecutive_productive_no_artificial_repair_browser():
    if not MJS.is_file():
        pytest.skip("productive consecutive mjs missing")
    EV.mkdir(parents=True, exist_ok=True)
    os.environ["HLM_P6E_S6_PRODUCTIVE_EVIDENCE_DIR"] = str(EV)
    env = os.environ.copy()
    env["POOLS_OB_DELTA_BOT_ROOT"] = str(
        Path(os.environ.get("POOLS_OB_DELTA_BOT_ROOT", str(REPO.parent / "pools+ob+delta_bot")))
    )
    env["HLM_E2E_PYTHON"] = str(REPO / "dashboard/.venv_test/bin/python3")
    proc = subprocess.run(
        ["node", str(MJS)],
        cwd=str(REPO),
        env=env,
        capture_output=True,
        text=True,
        timeout=1140,
    )
    if proc.stdout or proc.stderr:
        (EV / "stdout.txt").write_text(proc.stdout + proc.stderr, encoding="utf-8")
    report_path = EV / "p6e_same_process_consecutive_productive_report.json"
    assert proc.returncode == 0, (proc.stderr or "")[-4000:] + (proc.stdout or "")[-4000:]
    assert report_path.is_file()
    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert report.get("forbidden_helpers_used") == [], report.get("forbidden_helpers_used")
    assert report.get("verified") is True, report.get("failures")