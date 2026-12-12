"""Persistent sync BUSY lifecycle — drag reconcile, canonical sync epoch ownership."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest
from shutil import which

DASHBOARD_ROOT = Path(__file__).resolve().parents[2]
REPO = DASHBOARD_ROOT.parent
HLM_JS = DASHBOARD_ROOT / "static/js/research/hlm_hedge_manager_v1.js"
RC_JS = DASHBOARD_ROOT / "static/js/research/research_charts.js"
MJS = REPO / "hedge_line_manager_v1/tools/hlm_persistent_sync_busy_browser_e2e.mjs"
_NODE = which("node")


def test_hlm_drag_pending_reconciles_sync_on_confirm():
    text = HLM_JS.read_text(encoding="utf-8")
    assert "function reconcileLiveSyncUiFromPreview" in text
    assert "reconcileLiveSyncUiFromPreview({ preview: prev, validation: val });" in text
    assert "function finishHlmExitDragSyncUi" in text
    assert "finishHlmExitDragSyncUi: finishHlmExitDragSyncUi" in text


def test_hlm_canonical_sync_epoch_ownership():
    text = HLM_JS.read_text(encoding="utf-8")
    for needle in (
        "_hlmCanonicalSyncEpoch",
        "function applyCanonicalSyncStatus",
        "hlm_canonical_sync_scheduled",
        "hlm_canonical_sync_terminal",
        "hlm_canonical_sync_superseded",
        "withCanonicalSyncTimeout",
        "canonical_live_sync_timeout",
    ):
        assert needle in text, needle
    assert "applyCanonicalSyncStatus(epoch, syncUi.state, syncUi.detail)" in text


def test_research_charts_finishes_exit_drag_sync_after_native_amend():
    text = RC_JS.read_text(encoding="utf-8")
    assert "function hlmFinishExitDragSyncUi" in text
    assert "hlmHandleRealNativeAmendExitDrag" in text
    idx = text.index('hlmHandleRealNativeAmendExitDrag(wsBody, data, pane, "real_partial_tp_amend"')
    tail = text[idx : idx + 800]
    assert "hlmFinishNativeAmendDragUi" in text


@pytest.mark.skipif(not MJS.is_file(), reason="e2e script missing")
@pytest.mark.skipif(_NODE is None, reason="node missing")
def test_browser_persistent_sync_busy_e2e():
    node = os.environ.get("HLM_E2E_NODE") or _NODE or "node"
    proc = subprocess.run(
        [node, str(MJS)],
        cwd=str(REPO),
        env={
            **os.environ,
            "HLM_FORBID_LIVE_EXCHANGE_WRITES": "1",
            "HLM_PRODUCTION_BRIDGE_INDEPENDENCE": "1",
        },
        capture_output=True,
        text=True,
        timeout=600,
        check=False,
    )
    if proc.returncode != 0:
        raise AssertionError(proc.stdout + "\n" + proc.stderr)