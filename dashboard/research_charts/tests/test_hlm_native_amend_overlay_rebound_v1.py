"""Native amend overlay rebound — source wiring checks (no browser)."""

from __future__ import annotations

from pathlib import Path

DASHBOARD = Path(__file__).resolve().parents[2]
RC = DASHBOARD / "static/js/research/research_charts.js"
HLM = DASHBOARD / "static/js/research/hlm_hedge_manager_v1.js"
NODE_TEST = DASHBOARD / "tests/test_hlm_native_amend_overlay_authority_v1.js"


def test_merge_wired_in_load_overlays():
    text = RC.read_text(encoding="utf-8")
    assert "function mergeHlmNativeAmendOverlayAuthority" in text
    idx = text.index("async function loadOverlays")
    block = text[idx : idx + 4500]
    assert "mergeHlmNativeAmendOverlayAuthority" in block


def test_overlay_guard_api_exported():
    hlm = HLM.read_text(encoding="utf-8")
    rc = RC.read_text(encoding="utf-8")
    for needle in (
        "overlayGuard",
        "beginNativeAmendOverlayGuard",
        "noteLiveNativeAmendOutcome",
        "getLiveNativeAmendOverlayGuard",
    ):
        assert needle in hlm, needle
    assert "hlmHandleRealNativeAmendExitDrag" in rc


def test_partial_tp_amend_records_outcome_before_finish():
    text = RC.read_text(encoding="utf-8")
    assert '"real_partial_tp_amend"' in text
    assert "hlmNotifyNativeAmendOutcome" in text
    assert "hlmFinishNativeAmendDragUi" in text
    assert "function hlmHandleRealNativeAmendExitDrag" in text


def test_real_rehedge_amend_wired_like_partial_tp():
    text = RC.read_text(encoding="utf-8")
    assert '"real_rehedge_amend"' in text
    idx = text.index("function hlmHandleRealNativeAmendExitDrag")
    body = text[idx : idx + 1200]
    assert "real_rehedge_amend:" in body
    branch = text[text.index("const wsBodyExitBranch") : text.index("if (isHlmExitDrag && hlmExitDragTraceKey && !wsBodyExitBranch)")]
    assert "wsBody.real_rehedge_amend" in branch
    assert 'hlmHandleRealNativeAmendExitDrag(\n        wsBody,\n        data,\n        pane,\n        "real_rehedge_amend"' in text


def test_node_overlay_authority_scenarios():
    import os
    import subprocess

    if not NODE_TEST.is_file():
        return
    node = os.environ.get("HLM_E2E_NODE", "node")
    proc = subprocess.run(
        [node, str(NODE_TEST)],
        cwd=str(DASHBOARD),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr