"""P1HE-GB — launch isolated Playwright full browser E2E (fake exchange only)."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
MJS = REPO / "hedge_line_manager_v1/tools/p1hegb_full_browser_e2e.mjs"
HARNESS = REPO / "dashboard/research_charts/scripts/hlm_p1hegb_browser_e2e_harness_v1.py"


@pytest.mark.timeout(180)
def test_p1hegb_full_browser_e2e_subprocess():
    if not MJS.is_file() or not HARNESS.is_file():
        pytest.skip("e2e assets missing")
    env = os.environ.copy()
    env["HLM_AUDIT_READ_ONLY"] = "1"
    env["HLM_FORBID_LIVE_EXCHANGE_WRITES"] = "1"
    env["P1HEGB_E2E_PORT"] = "3197"
    proc = subprocess.run(
        ["node", str(MJS)],
        cwd=str(REPO),
        env=env,
        capture_output=True,
        text=True,
        timeout=150,
    )
    if proc.returncode != 0:
        sys.stderr.write(proc.stdout)
        sys.stderr.write(proc.stderr)
    assert proc.returncode == 0, proc.stderr[-1500:] if proc.stderr else proc.stdout[-1500:]