"""REAL START canonical input, pre-start sync, and lifecycle (focused)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

DASHBOARD_ROOT = Path(__file__).resolve().parents[2]
REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(DASHBOARD_ROOT))

from research_charts.hlm_live_preview_sync_v1 import SYNC_SYNCED, SYNC_STALE, assess_preview_sync  # noqa: E402
from research_charts.hlm_live_readiness_v1 import compute_preview_blockers  # noqa: E402
from research_charts.hlm_live_real_start_state_v1 import (  # noqa: E402
    active_pre_start_action_lines,
    archive_obsolete_pre_start_action_lines,
    clear_stale_pre_start_line_metadata,
    complete_pre_start_trade_lifecycle,
    detect_pre_start_drawing_conflicts,
    f0f_repeat_pair_required,
    pre_start_configuration_active,
)
from research_charts.tests.test_hlm_final_preview_sync_blocker_v1 import (  # noqa: E402
    _DOGE,
    four_line_env,
)

HLM_JS = REPO / "dashboard/static/js/research/hlm_hedge_manager_v1.js"


def test_clear_stale_metadata_strips_filled_without_real_session():
    line = {
        "hedge_action": "hedge_open_50",
        "exchange_status": "FILLED",
        "exchange_order_id": "old-order",
        "sim_drawing_id": "d-old",
    }
    out = clear_stale_pre_start_line_metadata(line, session_doc=None)
    assert "exchange_status" not in out
    assert "exchange_order_id" not in out


def test_archive_moves_off_chart_filled_lines():
    preview = {
        "symbol": "DOGEUSDT",
        "revision": 1,
        "action_lines": [
            {"hedge_action": "hedge_open_50", "sim_drawing_id": "d-on", "exchange_status": "DRAFT"},
            {
                "hedge_action": "hedge_close_25",
                "sim_drawing_id": "d-stale",
                "exchange_status": "FILLED",
                "exchange_order_id": "x1",
            },
        ],
        "archived_action_lines": [],
    }
    canon = [{"hedge_action": "hedge_open_50", "sim_drawing_id": "d-on"}]
    assert archive_obsolete_pre_start_action_lines(preview, session_doc=None, canonical_lines=canon)
    assert len(preview["action_lines"]) == 1
    assert preview["action_lines"][0]["sim_drawing_id"] == "d-on"
    assert any(a.get("sim_drawing_id") == "d-stale" for a in preview["archived_action_lines"])


def test_pre_start_assess_uses_real_sync_not_sim_fingerprint(four_line_env, monkeypatch):
    from research_charts.hlm_live_service_v1 import live_prepare

    monkeypatch.setattr(
        "research_charts.hlm_live_preflight_v1.fetch_linear_last_price_public",
        lambda _sym: __import__("decimal").Decimal("0.04600"),
    )
    ws = four_line_env["ws"]
    prep = live_prepare(
        ws,
        {
            "symbol": "DOGEUSDT",
            "planned_long_qty": "500",
            "entry_type": "Market",
            "force_refresh": False,
        },
    )
    preview = prep["preview"]
    preview.setdefault("sync_state", {})["status"] = SYNC_STALE
    preview["sync_state"]["reasons"] = ["sim_drawing_id_absent_on_chart", "action_line_count_mismatch"]
    stale_line = {
        "hedge_action": "hedge_open_50",
        "sim_drawing_id": "d-ghost-open",
        "exchange_status": "FILLED",
    }
    preview["action_lines"].append(stale_line)
    assess = assess_preview_sync(ws, preview, symbol="DOGEUSDT")
    assert assess.get("pre_start_real_sync") is True
    assert "sim_drawing_id_absent_on_chart" not in (assess.get("reasons") or [])
    assert all(not str(r).startswith("sim_") for r in (assess.get("reasons") or []))


def test_multiple_hedge_open_draft_reported_not_auto_picked(four_line_env):
    ws = four_line_env["ws"]
    preview = {"symbol": "DOGEUSDT", "action_lines": [], "live_setup_id": "hlm-dogeusdt-test"}
    d1 = ws._trp["make_hline"](symbol="DOGEUSDT", price=0.04786, created_on_timeframe="5m")
    d2 = ws._trp["make_hline"](symbol="DOGEUSDT", price=0.04814, created_on_timeframe="5m")
    for d in (d1, d2):
        ws.drawings.add_drawing(d)
    ws.persist_drawings()
    from research_charts.hlm_hedge_service_v1 import assign_hedge_action

    for d in (d1, d2):
        assign_hedge_action(
            ws,
            drawing_id=d.drawing_id,
            hedge_action="hedge_open_50",
            trigger_direction="down",
            drawing_lane="live",
        )
    ws.persist_drawings()
    conflicts = detect_pre_start_drawing_conflicts(ws, preview, symbol="DOGEUSDT")
    assert any(c.startswith("REAL_HEDGE_OPEN_MULTIPLE_DRAFT:") for c in conflicts)
    blk = compute_preview_blockers({**preview, "pre_start_validation_hints": conflicts, "readiness": {"data_source": "MOCK"}})
    assert "REAL_HEDGE_OPEN_MULTIPLE_DRAFT" in blk.get("exchange_blockers", [])


def test_f0f_ignores_off_chart_historical_close25(four_line_env):
    ws = four_line_env["ws"]
    preview = {
        "symbol": "DOGEUSDT",
        "action_lines": [
            {"hedge_action": "hedge_close_25", "sim_drawing_id": four_line_env["ids"]["hedge_close_25"]},
            {"hedge_action": "hedge_close_25", "sim_drawing_id": "d-historical-off-chart"},
        ],
    }
    assert f0f_repeat_pair_required(preview, ws, symbol="DOGEUSDT", session_doc=None) is False


def test_lifecycle_bump_after_trade_completion():
    preview = {
        "symbol": "DOGEUSDT",
        "trade_generation": 3,
        "action_lines": [
            {
                "hedge_action": "hedge_open_50",
                "sim_drawing_id": "d1",
                "exchange_status": "FILLED",
                "exchange_order_id": "o1",
            }
        ],
    }
    assert complete_pre_start_trade_lifecycle(preview, None, symbol="DOGEUSDT") is True
    assert preview["trade_generation"] == 4
    assert "exchange_status" not in preview["action_lines"][0]
    active = active_pre_start_action_lines(preview, session_doc=None)
    assert len(active) == 1


def test_pre_start_active_when_no_real_lock():
    preview = {"symbol": "DOGEUSDT"}
    assert pre_start_configuration_active(preview, symbol="DOGEUSDT", session_doc=None) is True


def test_js_hydration_and_qty_loop_guards():
    text = HLM_JS.read_text(encoding="utf-8")
    assert "hydrateRealOperatorFieldsFromStrategy" in text
    assert "hlmQtyClearedByUser" in text
    assert "isRealTradeQtyUninitialized" in text
    assert "_hlmCanonicalSyncQtyBlocked" in text
    assert "trade_fields_only: true" in text
    prep_idx = text.find("function buildLivePreparePayload")
    prep_chunk = text[prep_idx : prep_idx + 1400]
    assert prep_chunk.index("hlmTradeQty") < prep_chunk.index("hlmSimQty")