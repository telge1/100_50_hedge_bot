"""P1H-B — LIVE prepare/validate sync, Variant A ohne SIM fill, START-Button-Logik."""

from __future__ import annotations

import json
import re
import sys
from decimal import Decimal
from pathlib import Path

import pytest

DASHBOARD_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(DASHBOARD_ROOT))

from research_charts.hlm_hedge_service_v1 import assign_hedge_action  # noqa: E402
from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache  # noqa: E402
from research_charts.hlm_live_preview_sync_v1 import SYNC_STALE, SYNC_SYNCED  # noqa: E402
from research_charts.hlm_live_service_v1 import live_prepare, live_validate, validate_preview_doc  # noqa: E402
from research_charts.hlm_live_store_v1 import (  # noqa: E402
    live_setup_id_from_hedge,
    load_preview,
    resolve_live_preview_dir,
    save_preview,
)
from research_charts.hlm_setup_registry_v1 import setup_id_for_symbol  # noqa: E402
from research_charts.hlm_manual_sim_service_v1 import sim_prepare_entry  # noqa: E402
from research_charts.workspace_session import reset_workspace_for_tests  # noqa: E402

_DOGE = {
    "symbol": "DOGEUSDT",
    "tick_size": "0.00001",
    "qty_step": "1",
    "min_order_qty": "1",
    "price_scale": 5,
}

_HEDGE_ACTIONS = [
    ("hedge_open_50", 0.05270, "down"),
    ("hedge_close_25", 0.05200, "down"),
    ("hedge_close_rest", 0.05235, "up"),
]


def _add_hedge_line(ws, *, action: str, price: float, direction: str) -> str:
    d = ws._trp["make_hline"](symbol="DOGEUSDT", price=float(price), created_on_timeframe="5m")
    ws.drawings.add_drawing(d)
    ws.persist_drawings()
    assign_hedge_action(ws, drawing_id=d.drawing_id, hedge_action=action, trigger_direction=direction)
    ws.persist_drawings()
    return d.drawing_id


@pytest.fixture
def p1hb_env(monkeypatch, tmp_path):
    import research_charts.hlm_manual_sim_lab_v1 as lab_mod
    import research_charts.hlm_setup_registry_v1 as reg_mod
    import research_charts.workspace_session as ws_mod

    ud = tmp_path / "ud"
    preview = tmp_path / "live_preview"
    ud.mkdir(parents=True, exist_ok=True)
    preview.mkdir(parents=True, exist_ok=True)
    (ud / "sim_lab").mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("HLM_LIVE_PREVIEW_ENABLED", "1")
    monkeypatch.setenv("HLM_DEV_MODE", "1")
    monkeypatch.setenv("HLM_DEV_USER_DATA_DIR", str(ud))
    monkeypatch.setenv("HLM_LIVE_PREVIEW_DATA_DIR", str(preview))
    monkeypatch.setenv("HLM_LIVE_READINESS_MOCK", "1")
    monkeypatch.setenv("HLM_LIVE_V1_POLICY", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setattr(ws_mod, "USER_DATA_DIR", ud)
    monkeypatch.setattr(ws_mod, "DRAWINGS_PATH", ud / "drawings.json")
    monkeypatch.setattr(ws_mod, "SETTINGS_PATH", ud / "indicator_settings.json")
    monkeypatch.setattr(reg_mod, "_registry_path", lambda: ud / "hlm_symbol_setups.json")
    lab_mod._LAB_DIR_FN = lambda: ud / "sim_lab"
    clear_instrument_cache_for_tests()
    prime_instrument_cache("DOGEUSDT", _DOGE)
    ws = reset_workspace_for_tests()
    drawing_ids = []
    for action, price, direction in _HEDGE_ACTIONS:
        drawing_ids.append(_add_hedge_line(ws, action=action, price=price, direction=direction))
    return {"ws": ws, "drawing_ids": drawing_ids, "preview": preview}


def test_prepare_long_without_sim_fill_syncs_and_ready(p1hb_env):
    ws = p1hb_env["ws"]
    sim_prepare_entry(
        ws,
        {
            "symbol": "DOGEUSDT",
            "qty": "200",
            "order_type": "Limit",
            "limit_price": "0.05537",
        },
    )
    prep = live_prepare(
        ws,
        {
            "symbol": "DOGEUSDT",
            "planned_long_qty": "200",
            "entry_type": "Limit",
            "limit_price": "0.05537",
        },
    )
    assert prep["preview"]["strategy"]["planned_long_qty"] == "200"
    assert prep["preview"]["strategy"]["limit_price"] == "0.05537"
    assert prep["preview"]["sync_state"]["status"] == SYNC_SYNCED
    assert "PREVIEW_SIM_SYNC_STALE" not in (prep["validation"].get("exchange_blockers") or [])
    rev1 = int(prep["preview"]["revision"])

    prep2 = live_prepare(
        ws,
        {
            "symbol": "DOGEUSDT",
            "planned_long_qty": "400",
            "entry_type": "Limit",
            "limit_price": "0.05550",
        },
    )
    assert int(prep2["preview"]["revision"]) > rev1
    assert prep2["preview"]["strategy"]["planned_long_qty"] == "400"
    assert prep2["preview"]["strategy"]["limit_price"] == "0.05550"

    val = live_validate({"symbol": "DOGEUSDT"}, session=ws)
    vdoc = validate_preview_doc(val["preview"])
    assert val["preview"]["sync_state"]["status"] == SYNC_SYNCED
    assert vdoc["ready_for_start"] is True
    assert vdoc["structural_valid"] is True


def test_stale_preview_refresh_on_transfer(p1hb_env):
    ws = p1hb_env["ws"]
    root = resolve_live_preview_dir()
    sid = live_setup_id_from_hedge(setup_id_for_symbol("DOGEUSDT") or "hlm-dogeusdt")
    stale = {
        "preview_version": 1,
        "preview_id": "hlm-prev-stale-p1hb",
        "live_setup_id": sid,
        "symbol": "DOGEUSDT",
        "revision": 15,
        "status": "PREVIEW",
        "live_armed": False,
        "execution_locked": True,
        "strategy": {
            "planned_long_qty": "400",
            "entry_type": "Limit",
            "limit_price": "0.05416",
        },
        "action_lines": [
            {
                "live_line_ref": "ll-stale-1",
                "sim_drawing_id": "d-missing-on-chart",
                "hedge_action": "hedge_open_50",
                "trigger_direction": "down",
                "trigger_price_exchange": "0.05270",
            }
        ],
        "sync_state": {"status": SYNC_STALE, "reasons": ["sim_drawing_id_absent_on_chart"]},
    }
    save_preview(stale, root=root)

    out = live_prepare(
        ws,
        {
            "symbol": "DOGEUSDT",
            "planned_long_qty": "200",
            "entry_type": "Limit",
            "limit_price": "0.05537",
            "force_refresh": True,
        },
    )
    prev = out["preview"]
    assert int(prev["revision"]) > 15
    assert prev["strategy"]["planned_long_qty"] == "200"
    assert prev["strategy"]["limit_price"] == "0.05537"
    assert prev["sync_state"]["status"] == SYNC_SYNCED
    chart_ids = set(p1hb_env["drawing_ids"])
    assert chart_ids == {ln["sim_drawing_id"] for ln in prev["action_lines"]}
    open50 = next(ln for ln in prev["action_lines"] if ln["hedge_action"] == "hedge_open_50")
    assert open50["live_line_ref"] == "ll-stale-1"


def test_force_refresh_false_still_refreshes_when_stale(p1hb_env):
    ws = p1hb_env["ws"]
    r1 = live_prepare(ws, {"symbol": "DOGEUSDT", "planned_long_qty": "400"})
    d0 = p1hb_env["drawing_ids"][0]
    d = ws.drawings.get_drawing(d0)
    d.price = 0.053
    ws.drawings.update_drawing(d)
    ws.persist_drawings()
    loaded = load_preview("DOGEUSDT", r1["preview"]["live_setup_id"], root=resolve_live_preview_dir())
    assert (loaded.get("sync_state") or {}).get("status") in (SYNC_STALE, SYNC_SYNCED)

    r2 = live_prepare(
        ws,
        {
            "symbol": "DOGEUSDT",
            "planned_long_qty": "400",
            "force_refresh": False,
        },
    )
    assert not r2.get("idempotent")
    assert r2["preview"]["sync_state"]["status"] == SYNC_SYNCED


def test_frontend_start_button_gate_matches_backend(p1hb_env):
    js_path = DASHBOARD_ROOT / "static" / "js" / "research" / "hlm_hedge_manager_v1.js"
    text = js_path.read_text(encoding="utf-8")
    assert "function hlmLiveStartButtonEnabled" in text
    assert "window.__HLM_LIVE_START_BUTTON_ENABLED_FN" in text
    m = re.search(
        r"return realStartAllowed\(\) && val\.ready_for_start === true",
        text,
    )
    assert m, "START button must require realStartAllowed and ready_for_start"

    ws = p1hb_env["ws"]
    live_prepare(
        ws,
        {"symbol": "DOGEUSDT", "planned_long_qty": "200", "entry_type": "Limit", "limit_price": "0.05537"},
    )
    val = live_validate({"symbol": "DOGEUSDT"}, session=ws)
    backend_ready = validate_preview_doc(val["preview"])["ready_for_start"]
    assert backend_ready is True