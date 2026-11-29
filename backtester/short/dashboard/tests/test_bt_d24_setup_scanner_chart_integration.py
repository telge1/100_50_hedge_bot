"""BT-D24: setup scanner chart integration (read-only API + viewport)."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[4]
DASH = REPO / "backtester" / "short" / "dashboard"
os.environ["POOLS_OB_DELTA_BOT_ROOT"] = str(REPO)
if str(DASH) not in sys.path:
    sys.path.insert(0, str(DASH))

PILOT = REPO / "results/setup_scanner_runs/bt_d23_pilot_sep11_24h_v1/setups.json"


@pytest.fixture
def workspace():
    from research_charts.workspace_session import ResearchWorkspace

    return ResearchWorkspace()


@pytest.mark.skipif(not PILOT.is_file(), reason="BT-D23 pilot setups.json missing")
def test_load_catalog_and_viewport_sync(workspace):
    from research_charts.bt_d23_setup_scanner_backtester import (
        BACKTESTER_SOURCE,
        STRATEGY_ID,
        build_summary,
        load_setups_document,
        setup_to_position_spec,
    )

    doc, errs = load_setups_document("bt_d23_pilot_sep11_24h_v1")
    assert not errs and doc is not None
    summary = build_summary(doc, "bt_d23_pilot_sep11_24h_v1")
    assert summary["setup_count"] == 261
    assert summary["filled_trade_count"] == 0
    snap = workspace.load_bt_d23_setup_scanner_catalog(
        "DOGEUSDT", doc, summary, run_id="bt_d23_pilot_sep11_24h_v1", visible=True
    )
    assert snap["backtester"]["strategy_id"] == STRATEGY_ID
    assert snap["backtester"]["source"] == BACKTESTER_SOURCE
    assert snap["backtester"]["payload_kind"] == "bt_d23_setup_scanner_chart_integration_v1"
    assert "net_pnl" not in json.dumps(snap).lower()

    # 15:35 UTC window (single 5m bar + preview)
    t0 = 1757600100  # 2026-09-11T15:30:00Z approx - use exact from setup
    ref = next(
        s for s in doc["setups"] if s["decision_utc"] == "2026-09-11T15:35:00Z" and abs(s["pool_lower"] - 0.08681) < 1e-5
    )
    spec = setup_to_position_spec(ref, run_id="bt_d23_pilot_sep11_24h_v1", config_hash=doc.get("config_hash"))
    assert spec["entry"] == ref["planned_entry"]
    assert spec["stop"] == ref["planned_sl"]
    assert spec["target"] == ref["planned_tp"]
    assert "PLANNED SHORT" in spec["metadata"]["status_label"]

    from datetime import datetime, timezone

    dec = datetime.fromisoformat(ref["decision_utc"].replace("Z", "+00:00"))
    vu0 = int(dec.timestamp()) - 60
    vu1 = int(dec.timestamp()) + 3600
    snap2 = workspace.sync_bt_d23_setup_scanner_viewport(
        "DOGEUSDT", view_start_unix=vu0, view_end_unix=vu1
    )
    assert snap2["bt_d23_setup_scanner"]["setup_count_rendered"] >= 1
    assert snap2["backtester"]["plan_only"] is True


@pytest.mark.skipif(not PILOT.is_file(), reason="pilot missing")
def test_bt_d12_latest_still_loads(workspace):
    from research_charts.api import _bt_d12_latest_workspace_response

    snap = _bt_d12_latest_workspace_response("DOGEUSDT", visible=True)
    assert isinstance(snap, dict)
    assert snap.get("backtester", {}).get("source") == "bt_d12_latest_result_v1"


def test_discover_runs_lists_pilot():
    from research_charts.bt_d23_setup_scanner_backtester import discover_setup_scanner_runs

    runs = discover_setup_scanner_runs()
    if not PILOT.is_file():
        pytest.skip("pilot missing")
    ids = [r["run_id"] for r in runs]
    assert "bt_d23_pilot_sep11_24h_v1" in ids
