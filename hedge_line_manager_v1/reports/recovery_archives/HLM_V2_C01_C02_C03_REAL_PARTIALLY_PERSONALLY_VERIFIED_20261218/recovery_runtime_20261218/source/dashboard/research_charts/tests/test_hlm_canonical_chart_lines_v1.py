"""Canonical REAL chart line exclusivity, preview merge, and browser E2E."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

from research_charts.hlm_hedge_lifecycle_v1 import HEDGE_FILLED
from research_charts.hlm_hedge_overlay_exclusivity_v1 import (
    filter_canonical_suppressed_drawing_overlays,
    overlay_conflicts_with_real_partial_tp,
    real_partial_tp_binding,
    sim_hline_suppressed_for_canonical_real,
    strip_conflicting_partial_tp_drawing_overlays,
)
from research_charts.hlm_hedge_schema_v1 import EXECUTION_STATUS_ACTIVE
from research_charts.hlm_live_hedge_overlay_v1 import build_real_hedge_open_overlay
from research_charts.hlm_live_preview_sync_v1 import merge_confirmed_exchange_metadata_on_action_lines

REPO = Path(__file__).resolve().parents[3]
MJS = REPO / "hedge_line_manager_v1/tools/hlm_canonical_chart_lines_browser_e2e.mjs"


def test_merge_preserves_order_map_active():
    preview = {
        "live_setup_id": "hlm-x-live",
        "symbol": "DOGEUSDT",
        "action_lines": [
            {
                "live_line_ref": "ll-tp",
                "sim_drawing_id": "d-tp",
                "hedge_action": "hedge_close_25",
                "trigger_price_exchange": "0.04875",
            }
        ],
    }
    session = {
        "real_session_active": True,
        "order_map": {
            "ll-tp": {
                "order_id": "oid-tp",
                "confirmed_trigger_price": "0.04870",
                "hedge_action": "hedge_close_25",
                "drawing_id": "d-tp",
            }
        },
    }
    lines = merge_confirmed_exchange_metadata_on_action_lines(
        [
            {
                "live_line_ref": "ll-tp",
                "sim_drawing_id": "d-tp",
                "hedge_action": "hedge_close_25",
                "trigger_price_exchange": "0.04875",
                "ownership": "HLM_LIVE_PREVIEW",
            }
        ],
        preview=preview,
        symbol="DOGEUSDT",
        session_doc=session,
    )
    assert lines[0]["exchange_status"] == EXECUTION_STATUS_ACTIVE
    assert lines[0]["exchange_order_id"] == "oid-tp"
    assert lines[0]["trigger_price_exchange"] == "0.04870"


def test_partial_tp_sim_hline_suppressed_when_real_bound():
    session = {
        "real_session_active": True,
        "order_map": {
            "ll-tp": {
                "order_id": "tp-1",
                "hedge_action": "hedge_close_25",
                "drawing_id": "d-tp",
                "chart_kind": "hedge_close_25_real",
            }
        },
        "hedge_lifecycle_p1hfg": {"tp_ack": True, "tp_order_id": "tp-1"},
    }
    preview = {
        "action_lines": [
            {"live_line_ref": "ll-tp", "sim_drawing_id": "d-tp", "hedge_action": "hedge_close_25"}
        ]
    }
    assert sim_hline_suppressed_for_canonical_real(
        session,
        preview,
        "d-tp",
        {"hedge_action": "hedge_close_25", "owner": "HLM_SIM", "execution_status": "DRAFT"},
    )


def test_filter_keeps_real_partial_tp_exit_overlay():
    session = {
        "real_session_active": True,
        "order_map": {
            "ll-tp": {
                "order_id": "tp-1",
                "hedge_action": "hedge_close_25",
                "drawing_id": "d-tp",
                "chart_kind": "hedge_close_25_real",
            }
        },
        "hedge_lifecycle_p1hfg": {"tp_ack": True, "tp_order_id": "tp-1"},
    }
    preview = {
        "action_lines": [
            {"live_line_ref": "ll-tp", "sim_drawing_id": "d-tp", "hedge_action": "hedge_close_25"}
        ]
    }
    real_row = {
        "id": "hlm-exit:hlm-test:hedge_close_25_real",
        "metadata": {
            "hlm_system": True,
            "hlm_exit_kind": "hedge_close_25_real",
            "hedge_action": "hedge_close_25",
            "drawing_id": "d-tp",
        },
    }
    sim_row = {
        "id": "d-tp:line",
        "metadata": {
            "hedge_action": "hedge_close_25",
            "drawing_id": "d-tp",
            "owner": "HLM_SIM",
        },
    }
    out = filter_canonical_suppressed_drawing_overlays(
        [sim_row, real_row],
        symbol="DOGEUSDT",
        session=session,
        preview=preview,
    )
    ids = [o.get("id") for o in out]
    assert "hlm-exit:hlm-test:hedge_close_25_real" in ids
    assert "d-tp:line" not in ids


def test_strip_sim_partial_tp_overlay():
    setup = "hlm-test-canonical"
    overlays = [
        {"id": "d-tp:line", "metadata": {"hedge_action": "hedge_close_25", "drawing_id": "d-tp"}},
    ]
    session = {
        "real_session_active": True,
        "order_map": {
            "ll-tp": {"order_id": "tp-1", "drawing_id": "d-tp", "hedge_action": "hedge_close_25"},
        },
    }
    out = strip_conflicting_partial_tp_drawing_overlays(
        overlays,
        hedge_setup_id=setup,
        session=session,
        preview={"action_lines": [{"live_line_ref": "ll-tp", "sim_drawing_id": "d-tp", "hedge_action": "hedge_close_25"}]},
    )
    assert not any(o.get("id") == "d-tp:line" for o in out)


def test_hedge_open_overlay_hidden_after_fill():
    row = build_real_hedge_open_overlay(
        symbol="DOGEUSDT",
        setup_id="hlm-x-live",
        session={
            "real_session_active": True,
            "hedge_lifecycle_p1hfg": {"hedge_state": HEDGE_FILLED, "hedge_order_id": "h-1", "hedge_cum_filled_qty": "250"},
            "order_map": {"ll-h": {"order_id": "h-1", "hedge_action": "hedge_open_50"}},
        },
        preview={
            "action_lines": [
                {"live_line_ref": "ll-h", "hedge_action": "hedge_open_50", "trigger_price_exchange": "0.05"}
            ]
        },
    )
    assert row is None


@pytest.mark.skipif(not MJS.is_file(), reason="browser e2e script missing")
def test_canonical_chart_lines_browser_e2e():
    if not shutil_which("node"):
        pytest.skip("node missing")
    env = os.environ.copy()
    env["HLM_CANONICAL_CHART_LINES_E2E_PORT"] = os.environ.get("HLM_CANONICAL_CHART_LINES_E2E_PORT", "3227")
    py = REPO / "dashboard/.venv/bin/python3"
    if py.is_file():
        env["HLM_E2E_PYTHON"] = str(py)
    proc = subprocess.run(
        ["node", str(MJS)],
        cwd=str(REPO),
        env=env,
        capture_output=True,
        text=True,
        timeout=180,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr


def shutil_which(cmd: str) -> str | None:
    from shutil import which

    return which(cmd)