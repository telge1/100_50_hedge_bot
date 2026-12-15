"""Phase 4b.5 — browser START verification (fake exchange, transport guard)."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
E2E_NODE = REPO / "hedge_line_manager_v1/tools/e2e-node"
HARNESS = REPO / "dashboard/research_charts/scripts/hlm_cols_v1_simple_browser_harness_v1.py"
LONG_MJS = E2E_NODE / "hlm_v2_dashboard_browser_start_long_e2e.mjs"
SHORT_MJS = E2E_NODE / "hlm_v2_dashboard_browser_start_short_mirror_e2e.mjs"
PAINT_MJS = E2E_NODE / "hlm_v2_dashboard_browser_paint_step_e2e.mjs"


def _run_node(mjs: Path, *, env_extra: dict[str, str] | None = None, timeout: int = 62) -> subprocess.CompletedProcess[str]:
    if not mjs.is_file() or not HARNESS.is_file():
        pytest.skip("browser e2e assets missing")
    if not (E2E_NODE / "node_modules" / "playwright").is_dir():
        pytest.skip("playwright not installed — run npm install in hedge_line_manager_v1/tools/e2e-node")
    env = os.environ.copy()
    if env_extra:
        env.update(env_extra)
    env["HLM_AUDIT_READ_ONLY"] = "1"
    env["HLM_FORBID_LIVE_EXCHANGE_WRITES"] = "1"
    pools = os.environ.get("POOLS_OB_DELTA_BOT_ROOT") or "/home/telgenbuescher/projects/pools+ob+delta_bot"
    env["POOLS_OB_DELTA_BOT_ROOT"] = pools
    return subprocess.run(
        ["node", str(mjs)],
        cwd=str(E2E_NODE),
        env=env,
        capture_output=True,
        text=True,
        timeout=timeout,
    )


def _assert_pass(proc: subprocess.CompletedProcess[str]) -> None:
    if proc.returncode != 0:
        sys.stderr.write(proc.stdout)
        sys.stderr.write(proc.stderr)
    assert proc.returncode == 0, (proc.stderr or proc.stdout)[-3500:]
    assert '"pass":true' in proc.stdout.replace(" ", "") or '"pass": true' in proc.stdout


@pytest.mark.timeout(65)
def test_v2_dashboard_browser_paint_step_e2e():
    proc = _run_node(PAINT_MJS, env_extra={"HLM_V2_DASHBOARD_E2E_PORT": os.environ.get("HLM_V2_DASHBOARD_E2E_PORT", "3225")})
    _assert_pass(proc)


@pytest.mark.timeout(65)
def test_v2_dashboard_browser_start_long_e2e():
    proc = _run_node(LONG_MJS, env_extra={"HLM_V2_START_LONG_PORT": os.environ.get("HLM_V2_START_LONG_PORT", "3232")})
    _assert_pass(proc)


@pytest.mark.timeout(65)
def test_v2_dashboard_browser_start_short_mirror_e2e():
    proc = _run_node(
        SHORT_MJS,
        env_extra={"HLM_V2_START_SHORT_PORT": os.environ.get("HLM_V2_START_SHORT_PORT", "3233")},
    )
    _assert_pass(proc)