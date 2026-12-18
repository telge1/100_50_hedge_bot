"""Browser screenshot verify for Trading Box 2×2 layout (isolated static shell)."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
SCRIPT = REPO / "hedge_line_manager_v1/tools/hlm_trading_box_2x2_ui_browser_verify_v1.py"


@pytest.mark.timeout(120)
def test_hlm_trading_box_2x2_ui_browser_verify():
    if not SCRIPT.is_file():
        pytest.skip("2x2 UI browser verify script missing")
    env = os.environ.copy()
    env["HLM_AUDIT_READ_ONLY"] = "1"
    env["HLM_FORBID_LIVE_EXCHANGE_WRITES"] = "1"
    proc = subprocess.run(
        [sys.executable, str(SCRIPT)],
        cwd=str(REPO),
        env=env,
        capture_output=True,
        text=True,
        timeout=100,
    )
    if proc.returncode != 0:
        sys.stderr.write(proc.stdout)
        sys.stderr.write(proc.stderr)
    assert proc.returncode == 0, (proc.stderr or proc.stdout)[-4000:]
    assert "HLM_MODULAR_V2_PHASE4B2_TRADING_BOX_UI_BROWSER_VERIFY_PASS" in proc.stdout