"""Browser E2E — stale HLM_REAL drawing repair + parent/pane drag (isolated)."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest
from shutil import which

REPO = Path(__file__).resolve().parents[3]
MJS = REPO / "hedge_line_manager_v1/tools/hlm_real_drawing_ownership_browser_e2e.mjs"
_NODE = which("node")


@pytest.mark.skipif(not MJS.is_file(), reason="e2e script missing")
@pytest.mark.skipif(_NODE is None, reason="node missing")
def test_browser_stale_real_drawing_parent_drag_e2e():
    node = os.environ.get("HLM_E2E_NODE") or _NODE or "node"
    proc = subprocess.run(
        [node, str(MJS)],
        cwd=str(REPO),
        env={**os.environ, "HLM_FORBID_LIVE_EXCHANGE_WRITES": "1"},
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    if proc.returncode != 0:
        raise AssertionError(proc.stdout + "\n" + proc.stderr)