"""Targeted verification for Correction 02 candidate (checkpoint-local)."""

from __future__ import annotations

import subprocess
from pathlib import Path

CKPT = Path(__file__).resolve().parent
ORIG = CKPT / "original" / "research_charts.js"
CAND = CKPT / "candidate" / "research_charts.js"
DIFF = CKPT / "manifests" / "approved_unified.diff"
NODE = CKPT / "manifests" / "verify_correction_02_drag_completion_node_v1.mjs"
FROZEN_RC_SHA = "42b4ef43e98b5a6975421caef9e540404051c2deaa7caa39a37437aadb8cff94"
CANDIDATE_SHA = "e12a754f32866bcac5bd4835418b159dc3a8e55fe056253a19d100e222f1e56c"


def _sha256(p: Path) -> str:
    import hashlib

    return hashlib.sha256(p.read_bytes()).hexdigest()


def test_original_matches_frozen_production_sha():
    assert _sha256(ORIG) == FROZEN_RC_SHA


def test_candidate_manifest_sha():
    assert _sha256(CAND) == CANDIDATE_SHA


def test_single_approved_hunk_only():
    diff = DIFF.read_text(encoding="utf-8")
    hunk_headers = [ln for ln in diff.splitlines() if ln.startswith("@@")]
    assert len(hunk_headers) == 1
    assert "+      hlmFinishExitDragSyncUi(" in diff


def test_uncertain_handler_order_unchanged_in_candidate():
    text = CAND.read_text(encoding="utf-8")
    finish = text.index("function hlmFinishNativeAmendDragUi")
    handle = text.index("function hlmHandleRealNativeAmendExitDrag")
    assert finish < handle
    block = text[handle : handle + 2000]
    assert "hlmNotifyNativeAmendOutcome(amend" in block
    assert block.index("hlmNotifyNativeAmendOutcome") < block.index("hlmFinishNativeAmendDragUi")
    assert "keep_pending: uncertain" in block
    assert "!uncertain && window.HlmHedgeManager && window.HlmHedgeManager.refreshRealState" in block


def test_node_isolated_drag_completion_scenarios():
    prod = Path("/home/telgenbuescher/projects/spread_recovery_hedge_short_dev")
    proc = subprocess.run(
        ["node", str(NODE)],
        capture_output=True,
        text=True,
        check=False,
        env={
            **__import__("os").environ,
            "HLM_FROZEN_PRODUCTION_ROOT": str(prod),
        },
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr