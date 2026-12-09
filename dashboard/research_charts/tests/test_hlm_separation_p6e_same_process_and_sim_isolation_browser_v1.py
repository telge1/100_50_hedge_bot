"""P6E §6 same-process consecutive + §7 SIM/REAL isolation browser gates."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
S6 = REPO / "hedge_line_manager_v1/tools/hlm_separation_p6e_same_process_consecutive_browser_e2e.mjs"
S7 = REPO / "hedge_line_manager_v1/tools/hlm_separation_p6e_sim_real_isolation_browser_e2e.mjs"
EV_S6 = REPO / "hedge_line_manager_v1/reports/recovery_checkpoints/HLM_SEPARATION_P6E_SAME_PROCESS_CONSECUTIVE"
EV_S7 = REPO / "hedge_line_manager_v1/reports/recovery_checkpoints/HLM_SEPARATION_P6E_SIM_REAL_ISOLATION"


def _run_node(mjs: Path, evidence: Path, timeout: int) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env["POOLS_OB_DELTA_BOT_ROOT"] = str(
        Path(os.environ.get("POOLS_OB_DELTA_BOT_ROOT", str(REPO.parent / "pools+ob+delta_bot")))
    )
    env["HLM_E2E_PYTHON"] = str(REPO / "dashboard/.venv_test/bin/python3")
    return subprocess.run(
        ["node", str(mjs)],
        cwd=str(REPO),
        env=env,
        capture_output=True,
        text=True,
        timeout=timeout,
    )


@pytest.mark.timeout(900)
def test_p6e_same_process_consecutive_real_trades_browser():
    if not S6.is_file():
        pytest.skip("s6 mjs missing")
    EV_S6.mkdir(parents=True, exist_ok=True)
    os.environ["HLM_P6E_S6_EVIDENCE_DIR"] = str(EV_S6)
    proc = _run_node(S6, EV_S6, 840)
    if proc.stdout:
        (EV_S6 / "stdout.txt").write_text(proc.stdout + proc.stderr, encoding="utf-8")
    report_path = EV_S6 / "p6e_same_process_consecutive_report.json"
    assert proc.returncode == 0, proc.stderr[-3000:] + proc.stdout[-3000:]
    assert report_path.is_file()
    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert report.get("verified") is True, report.get("failures")


@pytest.mark.timeout(900)
def test_p6e_sim_real_isolation_browser_matrix():
    if not S7.is_file():
        pytest.skip("s7 mjs missing")
    EV_S7.mkdir(parents=True, exist_ok=True)
    os.environ["HLM_P6E_S7_EVIDENCE_DIR"] = str(EV_S7)
    proc = _run_node(S7, EV_S7, 840)
    if proc.stdout:
        (EV_S7 / "stdout.txt").write_text(proc.stdout + proc.stderr, encoding="utf-8")
    report_path = EV_S7 / "p6e_sim_real_isolation_matrix.json"
    assert proc.returncode == 0, proc.stderr[-3000:] + proc.stdout[-3000:]
    assert report_path.is_file()
    matrix = json.loads(report_path.read_text(encoding="utf-8"))
    assert matrix.get("verified") is True, matrix.get("failures")