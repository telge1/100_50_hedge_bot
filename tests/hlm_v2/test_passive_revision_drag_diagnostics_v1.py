"""Passive revision + drag diagnostics — production code and structural checks."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
RC = REPO / "dashboard/static/js/research/research_charts.js"
HM = REPO / "dashboard/static/js/research/hlm_hedge_manager_v1.js"
CH = REPO / "dashboard/static/research_trp/chart.js"
NODE_PROD_TEST = (
    REPO / "dashboard/static/js/research/tests/hlm_passive_diag_trace_production_v1.test.js"
)
LEGACY_DRAG_TEST = (
    REPO / "dashboard/static/js/research/tests/hlm_live_preview_drag_dispatch_v1.test.js"
)

EXPECTED_TRACE_EVENTS = {
    "hlm_preview_drag_http_response",
    "hlm_preview_drag_payload",
    "hlm_preview_revision_write",
    "hlm_host_drag_message_received",
    "hlm_iframe_drag_post_message",
}


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def test_trace_event_names_present():
    blobs = _read(RC) + _read(HM) + _read(CH)
    for ev in EXPECTED_TRACE_EVENTS:
        assert ev in blobs, f"missing trace event name {ev}"


def test_no_unauthorized_lifecycle_revision_exports():
    hm = _read(HM)
    assert "captureRevisionTraceSnapshot" not in hm
    assert "emitPreviewRevisionWrite" not in hm


def test_dispatch_returns_sendjson_without_chained_then():
    rc = _read(RC)
    block = rc.split("function dispatchHlmLivePreviewDrag", 1)[1].split("function rollbackHedgePreviewDragChart", 1)[0]
    assert 'return sendJson("/api/research/hlm/live/preview/drag"' in block
    assert 'sendJson("/api/research/hlm/live/preview/drag"' in block
    after_send = block.split('sendJson("/api/research/hlm/live/preview/drag"', 1)[1]
    assert ".then(function" not in after_send.split("});", 1)[0]


def test_host_drag_diag_isactive_before_role_resolution():
    rc = _read(RC)
    anchor = rc.index("hlm_host_drag_message_received")
    pre = rc[anchor - 900 : anchor]
    role_idx = pre.rfind("hlmTradingDragRoleFromData")
    gate_idx = pre.rfind('data.type === "drag"')
    assert role_idx >= 0 and gate_idx >= 0
    gate = pre[gate_idx:role_idx]
    assert "isActive()" in gate


def test_node_production_trace_gate_behavior():
    proc = subprocess.run(
        ["node", "--test", str(NODE_PROD_TEST)],
        cwd=str(REPO / "dashboard"),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr


LEGACY_DRAG_CMD = [
    "node",
    "--test",
    "static/js/research/tests/hlm_live_preview_drag_dispatch_v1.test.js",
]
SYNC_LOGIC = REPO / "dashboard/static/js/research/hlm_live_chart_sync_logic_v1.js"


def _git_blob_sha(ref: str, rel: str) -> str:
    proc = subprocess.run(
        ["git", "show", f"{ref}:{rel}"],
        cwd=str(REPO),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0
    import hashlib

    return hashlib.sha256(proc.stdout.encode("utf-8")).hexdigest()


def test_legacy_drag_dispatch_identical_preexisting_failure():
    """Identical command as documented RCA; sync logic unchanged between baseline and HEAD."""
    rel = SYNC_LOGIC.relative_to(REPO).as_posix()
    assert _git_blob_sha("0f32ac0c", rel) == _git_blob_sha("HEAD", rel), (
        "sync logic module changed — run legacy test at both refs separately"
    )
    run = subprocess.run(
        LEGACY_DRAG_CMD,
        cwd=str(REPO / "dashboard"),
        capture_output=True,
        text=True,
        check=False,
    )
    assert run.returncode != 0, "expected pre-existing require() failure"
    combined = run.stdout + run.stderr
    assert "compareSetupResetEpoch is not defined" in combined, combined[:500]