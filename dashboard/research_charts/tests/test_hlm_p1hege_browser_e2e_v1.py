"""P1HE-GE isolated browser E2E (three pointer drags)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

_REPO = Path(__file__).resolve().parents[3]
_E2E_MJS = _REPO / "hedge_line_manager_v1/tools/p1hege_full_browser_e2e.mjs"


@pytest.mark.timeout(180)
def test_p1hege_full_browser_e2e_three_drags():
    if not _E2E_MJS.is_file():
        pytest.skip("p1hege e2e script missing")
    try:
        subprocess.run(["node", "--version"], check=True, capture_output=True)
    except (OSError, subprocess.CalledProcessError):
        pytest.skip("node not available")
    env = os.environ.copy()
    env.setdefault("P1HEGE_E2E_PORT", "3199")
    proc = subprocess.run(
        ["node", str(_E2E_MJS)],
        cwd=str(_REPO),
        env=env,
        capture_output=True,
        text=True,
        timeout=150,
    )
    out = (proc.stdout or "").strip()
    assert proc.returncode == 0, f"e2e exit {proc.returncode} stderr={proc.stderr[-1500:]}"
    key = '"tmpRoot"'
    ki = out.find(key)
    assert ki >= 0, f"no e2e log in stdout tail: {out[-800:]}"
    start = out.rfind("{", 0, ki)
    log = json.loads(out[start:])
    assert log.get("pass") is True
    assert len(log.get("browser_drags") or []) == 3
    for row in log["browser_drags"]:
        assert row.get("ok")