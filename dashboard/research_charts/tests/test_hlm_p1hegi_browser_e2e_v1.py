"""P1HE-GI browser E2E — noisy state polls + immediate chart purge after cancel."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

_REPO = Path(__file__).resolve().parents[3]
_E2E_MJS = _REPO / "hedge_line_manager_v1/tools/p1hegi_full_browser_e2e.mjs"


@pytest.mark.timeout(300)
def test_p1hegi_full_browser_e2e_three_cycles_under_load():
    if not _E2E_MJS.is_file():
        pytest.skip("p1hegi e2e script missing")
    try:
        subprocess.run(["node", "--version"], check=True, capture_output=True)
    except (OSError, subprocess.CalledProcessError):
        pytest.skip("node not available")
    env = os.environ.copy()
    env.setdefault("P1HEGI_E2E_PORT", "3203")
    env.setdefault("P1HEGI_SLOW_STATE_MS", "350")
    proc = subprocess.run(
        ["node", str(_E2E_MJS)],
        cwd=str(_REPO),
        env=env,
        capture_output=True,
        text=True,
        timeout=280,
    )
    out = (proc.stdout or "").strip()
    assert proc.returncode == 0, f"e2e exit {proc.returncode} stderr={(proc.stderr or '')[-2500:]}"
    ki = out.find('"tmpRoot"')
    assert ki >= 0, f"no e2e log: {out[-800:]}"
    log = json.loads(out[out.rfind("{", 0, ki) :])
    assert log.get("pass") is True
    assert len(log.get("cycles") or []) == 3
    for row in log["cycles"]:
        assert row.get("cancel_ok") is not False
        assert row.get("restart_ok") is True
        assert row.get("chart_real_after_cancel") == 0