"""Node harness for hlm_p1_preview_sync_client_logic_v1 (productive JS scheduling)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TEST_JS = ROOT / "dashboard/static/js/research/tests/hlm_p1_preview_sync_client_logic_v1.test.js"


def test_hlm_p1_preview_sync_client_logic_node():
    proc = subprocess.run(
        ["node", "--test", str(TEST_JS)],
        cwd=str(ROOT / "dashboard/static/js/research"),
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "hlm_p1_preview_sync_client_logic_v1_tests_ok" in proc.stdout