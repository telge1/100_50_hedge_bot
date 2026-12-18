"""Simple trading panel — browser/API E2E (isolated, no live exchange)."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
MJS = REPO / "hedge_line_manager_v1/tools/hlm_simple_trading_panel_browser_e2e.mjs"
NODE = Path.home() / ".nvm/versions/node/v22.12.0/bin/node"


@pytest.mark.timeout(240)
def test_hlm_simple_trading_panel_automatic_live_sync_e2e():
    if not MJS.is_file():
        pytest.skip("simple panel e2e script missing")
    node = str(NODE) if NODE.is_file() else "node"
    env = os.environ.copy()
    env["HLM_AUDIT_READ_ONLY"] = "1"
    env["HLM_FORBID_LIVE_EXCHANGE_WRITES"] = "1"
    env["HLM_HEDGE_STOP_NATIVE_AMEND"] = "1"
    env["HLM_SIMPLE_PANEL_E2E_PORT"] = os.environ.get("HLM_SIMPLE_PANEL_E2E_PORT", "3211")
    proc = subprocess.run(
        [node, str(MJS)],
        cwd=str(REPO),
        env=env,
        capture_output=True,
        text=True,
        timeout=220,
    )
    if proc.returncode != 0:
        sys.stderr.write(proc.stdout)
        sys.stderr.write(proc.stderr)
    assert proc.returncode == 0, (proc.stderr or proc.stdout)[-3000:]
    assert "HLM_SIMPLE_TRADING_PANEL_AUTOMATIC_LIVE_SYNC_PASS" in proc.stdout