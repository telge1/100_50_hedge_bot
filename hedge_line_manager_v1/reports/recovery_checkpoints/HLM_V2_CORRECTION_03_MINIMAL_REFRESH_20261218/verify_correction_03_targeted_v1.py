"""Targeted verification for Correction 03 minimal refresh (checkpoint-local)."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

CKPT = Path(__file__).resolve().parent
ORIG = CKPT / "original" / "hlm_hedge_manager_v1.js"
CAND = CKPT / "candidate" / "hlm_hedge_manager_v1.js"
DIFF = CKPT / "manifests" / "approved_unified.diff"
NODE = CKPT / "manifests" / "verify_correction_03_drag_lock_node_v1.mjs"
FROZEN_SHA = "9bd40d1a9cd4545bf805f13540f47c27bf2fbf5ab961be7d2968387683a27f44"
CAND_SHA = "d953cc4d3533cb6ad584e29392516ceda02aed8a2913ff6b765565b5c0056c6d"


def _sha256(p: Path) -> str:
    import hashlib

    return hashlib.sha256(p.read_bytes()).hexdigest()


def test_original_frozen_sha():
    assert _sha256(ORIG) == FROZEN_SHA


def test_candidate_sha():
    assert _sha256(CAND) == CAND_SHA


def test_single_hunk_condition_only():
    diff = DIFF.read_text(encoding="utf-8")
    assert len([ln for ln in diff.splitlines() if ln.startswith("@@")]) == 1
    assert "+        } else if (sessionLive || fpChanged) {" in diff
    assert "-        } else if (fpChanged) {" in diff


def test_panel_and_session_end_blocks_unchanged():
    o = ORIG.read_text(encoding="utf-8")
    c = CAND.read_text(encoding="utf-8")
    # single-line overlay gate change only
    assert o.replace("        } else if (fpChanged) {", "        } else if (sessionLive || fpChanged) {", 1) == c
    for needle in (
        "if (!opts.skip_panel_refresh && (fpChanged || opts.force_panel_refresh))",
        "} else if (!sessionLive && fpBefore != null)",
        "if (sessionLive) {\n        _lastRealOrderMapFingerprint = fp;",
        'skip_reason: "unchanged_fingerprint"',
    ):
        assert needle in c


def test_overlay_schedule_decision_table():
    """Isolated logic: active session + unchanged fp schedules refresh only on candidate."""

    def schedules_overlay(session_live: bool, fp_changed: bool, production: bool) -> bool:
        pending_entry = False
        skip = False
        fp_before = "x" if not session_live else "same"
        if skip:
            return False
        if pending_entry:
            return True
        if production:
            gate = fp_changed
        else:
            gate = session_live or fp_changed
        if gate:
            return True
        if not session_live and fp_before is not None:
            return True
        return False

    # (1) active REAL unchanged fingerprint
    assert schedules_overlay(True, False, production=True) is False
    assert schedules_overlay(True, False, production=False) is True
    # inactive session-end path unchanged
    assert schedules_overlay(False, False, production=False) is True
    assert schedules_overlay(False, False, production=True) is True
    # fp changed still schedules
    assert schedules_overlay(True, True, production=True) is True


def test_poll_refresh_rate_estimate():
    """12 light polls / minute while REAL active; debounce coalesces per tick."""
    light_poll_interval_s = 5
    polls_per_minute = 60 / light_poll_interval_s
    assert polls_per_minute == 12.0
    full_poll_extra_per_minute = 60 / 40  # every 8th light tick at 5s => 40s
    assert abs(full_poll_extra_per_minute - 1.5) < 0.01


def test_node_drag_lock_unchanged():
    proc = subprocess.run(
        ["node", str(NODE)],
        capture_output=True,
        text=True,
        check=False,
        env={
            **__import__("os").environ,
            "HLM_C03_CANDIDATE_HLM": str(CAND),
        },
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr


def test_candidate_trace_path_still_valid():
    text = CAND.read_text(encoding="utf-8")
    assert 'path: "debounced_fingerprint_changed"' in text
    assert "sessionLive || fpChanged" in text