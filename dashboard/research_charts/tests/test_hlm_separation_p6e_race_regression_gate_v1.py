"""P6E — targeted race / reconciliation regression gate (existing modules)."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
PY = REPO / "dashboard/.venv_test/bin/python3"
DASH = REPO / "dashboard"
POOLS = Path(os.environ.get("POOLS_OB_DELTA_BOT_ROOT", str(REPO.parent / "pools+ob+delta_bot")))

RACE_MODULES = [
    "research_charts/tests/test_hlm_p1hfb_autonomous_worker_v1.py::test_duplicate_exec_id_ignored",
    "research_charts/tests/test_hlm_worker_realtime_v1.py::test_duplicate_exec_id",
    "research_charts/tests/test_hlm_p5a_combined_be_v1.py::test_duplicate_execution_idempotent",
    "research_charts/tests/test_hlm_position_authority_p2a_v1.py",
    "research_charts/tests/test_hlm_hedge_cancel_authorization_p2c_fail_closed_v1.py",
    "research_charts/tests/test_hlm_p1hfd_cancel_outcome_ws_lock_v1.py",
    "research_charts/tests/test_hlm_real_amend_intent_completion_v1.py",
    "research_charts/tests/test_hlm_p1gc_pending_entry_ownership_v1.py",
]


@pytest.mark.timeout(600)
def test_p6e_race_and_reconciliation_regression_bundle():
    py = str(PY) if PY.is_file() else "python3"
    env = os.environ.copy()
    env.update(
        {
            "PYTHONPATH": f"{DASH / 'research_charts'}:{REPO}:{DASH}:{POOLS}",
            "HLM_AUDIT_READ_ONLY": "1",
            "HLM_FORBID_LIVE_EXCHANGE_WRITES": "1",
        }
    )
    proc = subprocess.run(
        [py, "-m", "pytest", *RACE_MODULES, "-q", "--tb=line"],
        cwd=str(DASH),
        env=env,
        capture_output=True,
        text=True,
        timeout=540,
    )
    out_path = (
        REPO
        / "hedge_line_manager_v1/reports/recovery_checkpoints/HLM_SEPARATION_P6E_RACE_REGRESSION_GATE.txt"
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(proc.stdout + "\n" + proc.stderr, encoding="utf-8")
    assert proc.returncode == 0, proc.stdout[-2000:] + proc.stderr[-2000:]