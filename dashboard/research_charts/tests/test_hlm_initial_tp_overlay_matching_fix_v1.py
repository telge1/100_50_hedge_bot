"""INITIAL_TP_OVERLAY_MATCHING_FIX — hlmDragRoleToExitKinds initial_long_tp alias (de1ffd5f baseline)."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

DASHBOARD = Path(__file__).resolve().parents[2]
HLM_JS = DASHBOARD / "static/js/research/hlm_hedge_manager_v1.js"
NODE_TEST = DASHBOARD / "tests/test_hlm_initial_tp_overlay_matching_fix_v1.js"


def test_hlm_drag_role_long_tp_maps_initial_long_tp_exit_kind():
    text = HLM_JS.read_text(encoding="utf-8")
    assert 'if (r === "long_tp") return ["long_tp", "initial_long_tp"];' in text
    assert "function hlmDragRoleToExitKinds(role)" in text
    # Other roles must remain unchanged (grep spot-check, no broad refactors).
    assert 'if (r === "short_sl") return ["short_sl"];' in text
    assert 'if (r === "hedge_close_25") return ["hedge_close_25_real", "hedge_close_25"];' in text


def test_node_initial_tp_overlay_guard_matching_scenarios():
    node = os.environ.get("HLM_E2E_NODE", "node")
    proc = subprocess.run(
        [node, str(NODE_TEST)],
        cwd=str(DASHBOARD),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, (proc.stdout or "") + (proc.stderr or "")


def test_research_charts_overlay_match_still_uses_hlm_drag_role_mapping():
    """Guard merge in research_charts.js remains wired to HlmHedgeManager.hlmDragRoleToExitKinds."""
    rc = (DASHBOARD / "static/js/research/research_charts.js").read_text(encoding="utf-8")
    assert "function hlmOverlayMatchesNativeAmendGuard(o, guard)" in rc
    assert "hlmDragRoleToExitKinds(guard.role)" in rc
    assert "function mergeHlmNativeAmendOverlayAuthority" in rc