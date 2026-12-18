"""P4 browser integration via canonical P6D dashboard harness (isolated mock port)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

WORKTREE = Path(__file__).resolve().parents[3]
MJS = WORKTREE / "hedge_line_manager_v1/tools/hlm_separation_p6d_productive_pointer_browser_e2e.mjs"
TOOLS_CWD = WORKTREE
NODE = Path.home() / ".nvm/versions/node/v22.12.0/bin/node"
EVIDENCE = WORKTREE / "hedge_line_manager_v1/reports/recovery_checkpoints/HLM_P4_NATIVE_AMEND_LATENCY_BROWSER"
PORT = os.environ.get("HLM_P4_E2E_PORT", "3341")


def _run_browser(*, cooperative_yield: str) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env["HLM_AUDIT_READ_ONLY"] = "1"
    env["HLM_FORBID_LIVE_EXCHANGE_WRITES"] = "1"
    env["HLM_TEST_ALLOW_EXCHANGE_MOCK"] = "1"
    env["HLM_LIVE_MOCK_EXECUTION"] = "1"
    env["HLM_LIVE_READINESS_MOCK"] = "1"
    env["HLM_LIVE_USER_REAL_ARMED"] = "0"
    env["HLM_LIVE_REAL_WRITES"] = "0"
    for key in list(env.keys()):
        if key.startswith("BYBIT_") or key in ("API_KEY", "API_SECRET"):
            env.pop(key, None)
    env["HLM_P5_CODE_ROOT"] = str(WORKTREE)
    env["HLM_P4_BROWSER_E2E"] = "1"
    env["POOLS_OB_DELTA_BOT_ROOT"] = "/home/telgenbuescher/projects/pools+ob+delta_bot"
    env["HLM_COOPERATIVE_YIELD_ENABLED"] = cooperative_yield
    env["HLM_P6D_EVIDENCE_DIR"] = str(EVIDENCE / ("yield_" + cooperative_yield))
    env["HLM_P6D_E2E_PORT"] = PORT if cooperative_yield == "1" else str(int(PORT) + 1)
    env["HLM_P6D_RUN_COUNT"] = "1"
    node = str(NODE) if NODE.is_file() else "node"
    return subprocess.run(
        [node, str(MJS)],
        cwd=str(TOOLS_CWD),
        env=env,
        capture_output=True,
        text=True,
        timeout=660,
    )


@pytest.mark.timeout(1400)
def test_p4_canonical_dashboard_native_amend_yield_on_off():
    if not MJS.is_file():
        pytest.skip("P6D browser e2e script missing")
    results = {}
    for flag in ("1", "0"):
        proc = _run_browser(cooperative_yield=flag)
        if proc.returncode != 0:
            sys.stderr.write(proc.stdout)
            sys.stderr.write(proc.stderr)
        assert "HLM_SEPARATION_P6D_PRODUCTIVE_REAL_POINTER_NATIVE_AMEND_BROWSER_E2E_DONE" in proc.stdout
        report_path = EVIDENCE / f"yield_{flag}" / "p6d_browser_report.json"
        assert report_path.is_file(), report_path
        rep = json.loads(report_path.read_text(encoding="utf-8"))
        assert rep.get("verified") is True, rep
        results[flag] = rep
        assert proc.returncode == 0
    summary_path = EVIDENCE / "p4_latency_compare.json"
    summary_path.parent.mkdir(parents=True, exist_ok=True)
    summary_path.write_text(json.dumps({"yield_on": results["1"], "yield_off": results["0"]}, indent=2), encoding="utf-8")