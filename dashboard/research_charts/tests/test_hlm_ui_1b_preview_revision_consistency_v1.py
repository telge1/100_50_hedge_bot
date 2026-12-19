"""UI-1B — preview revision watermark consistency (frontend + server stale guard)."""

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
HARNESS = REPO / "hedge_line_manager_v1/tools/hlm_ui_1b_preview_revision_mutation_harness_v1.mjs"
_NODE = which("node")


def test_validate_uses_preview_mutation_queue():
    text = HLM_JS.read_text(encoding="utf-8")
    assert "live_validate" in text
    idx = text.index('valBtn.addEventListener("click"')
    block = text[idx : idx + 1200]
    assert "enqueuePreviewMutation" in block
    assert "/api/research/hlm/live/preview/validate" in block
    assert "ctx.renderAccepted" in block


def test_skip_render_blocks_presentation_revision_above_watermark():
    text = HLM_JS.read_text(encoding="utf-8")
    assert "presentation_revision_mismatch_watermark" in text


def test_authority_recovered_without_commit_is_error_not_success():
    text = RC_JS.read_text(encoding="utf-8")
    assert "authority_recovered && !dragMutation.operator_command_committed" in text
    idx = text.index("authority_recovered && !dragMutation.operator_command_committed")
    block = text[idx : idx + 800]
    assert "Drag bereits übernommen" not in block
    assert "Ziehen bitte wiederholen" in block


def test_drag_payload_prefers_revision_watermark():
    text = RC_JS.read_text(encoding="utf-8")
    assert "getRevisionWatermark(symEarly)" in text


def test_live_preview_drag_success_does_not_double_skip_render():
    text = RC_JS.read_text(encoding="utf-8")
    assert "live_preview_drag_success" not in text


@pytest.mark.skipif(_NODE is None, reason="node missing")
def test_ui_1b_preview_revision_mutation_harness():
    proc = subprocess.run(
        [_NODE, str(HARNESS)],
        cwd=str(REPO),
        env={**os.environ},
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    if proc.returncode != 0:
        raise AssertionError(proc.stdout + "\n" + proc.stderr)
    assert "UI1B_preview_revision_harness_pass" in proc.stdout