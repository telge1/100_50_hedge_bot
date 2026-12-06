"""Compact trading panel workflow — browser E2E (isolated, no live exchange)."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
MJS = REPO / "hedge_line_manager_v1/tools/hlm_compact_trading_panel_workflow_browser_e2e.mjs"
NODE = Path.home() / ".nvm/versions/node/v22.12.0/bin/node"


@pytest.mark.timeout(300)
def test_hlm_compact_trading_panel_workflow_browser_e2e():
    if not MJS.is_file():
        pytest.skip("compact panel workflow e2e script missing")
    node = str(NODE) if NODE.is_file() else "node"
    env = os.environ.copy()
    env["HLM_AUDIT_READ_ONLY"] = "1"
    env["HLM_FORBID_LIVE_EXCHANGE_WRITES"] = "1"
    env["HLM_LIVE_PREVIEW_ENABLED"] = "1"
    env["HLM_COMPACT_PANEL_E2E_PORT"] = os.environ.get("HLM_COMPACT_PANEL_E2E_PORT", "3217")
    proc = subprocess.run(
        [node, str(MJS)],
        cwd=str(REPO),
        env=env,
        capture_output=True,
        text=True,
        timeout=280,
    )
    if proc.returncode != 0:
        sys.stderr.write(proc.stdout)
        sys.stderr.write(proc.stderr)
    assert proc.returncode == 0, (proc.stderr or proc.stdout)[-4000:]
    assert "HLM_COMPACT_TRADING_PANEL_WORKFLOW_VERIFIED" in proc.stdout