"""Node harness for hlm_live_chart_sync_logic_v1 (non-browser)."""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.skip(
    reason="HLM_V2_CHART_BASELINE_RESTORE_DEC16_DEACTIVATED: chart sync logic unloaded from production template"
)

import subprocess
from pathlib import Path

DASHBOARD_ROOT = Path(__file__).resolve().parents[1]
TEST_JS = (
    DASHBOARD_ROOT / "static" / "js" / "research" / "tests" / "hlm_live_chart_sync_logic_v1.test.js"
)


def test_hlm_live_chart_sync_logic_node():
    proc = subprocess.run(
        ["node", "--test", str(TEST_JS)],
        cwd=str(DASHBOARD_ROOT / "static" / "js" / "research"),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "hlm_live_chart_sync_logic_v1_tests_ok" in proc.stdout