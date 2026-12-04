"""COLS V1 — four verification gates (isolated, no live exchange)."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
MJS = REPO / "hedge_line_manager_v1/tools/cols_v1_simple_browser_e2e.mjs"
HARNESS = REPO / "dashboard/research_charts/scripts/hlm_cols_v1_simple_browser_harness_v1.py"


@pytest.mark.timeout(240)
def test_cols_v1_simple_browser_e2e_bundle():
    if not MJS.is_file() or not HARNESS.is_file():
        pytest.skip("cols e2e assets missing")
    env = os.environ.copy()
    env["HLM_AUDIT_READ_ONLY"] = "1"
    env["HLM_FORBID_LIVE_EXCHANGE_WRITES"] = "1"
    env["HLM_HEDGE_STOP_NATIVE_AMEND"] = "1"
    env["COLS_V1_E2E_PORT"] = os.environ.get("COLS_V1_E2E_PORT", "3220")
    proc = subprocess.run(
        ["node", str(MJS)],
        cwd=str(REPO),
        env=env,
        capture_output=True,
        text=True,
        timeout=220,
    )
    if proc.returncode != 0:
        sys.stderr.write(proc.stdout)
        sys.stderr.write(proc.stderr)
    assert proc.returncode == 0, (proc.stderr or proc.stdout)[-2500:]
    assert '"pass": true' in proc.stdout