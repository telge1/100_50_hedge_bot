"""P1HFL-B — LIVE preview drag returns hlm workspace + full validation + blocker copy."""

from __future__ import annotations

import sys
from decimal import Decimal
from pathlib import Path

import pytest

DASHBOARD_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(DASHBOARD_ROOT))

from research_charts.hlm_hedge_service_v1 import assign_hedge_action  # noqa: E402
from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache  # noqa: E402
from research_charts.hlm_live_blocker_display_v1 import min_notional_blocker_detail_lines  # noqa: E402
from research_charts.hlm_live_service_v1 import live_drag, live_prepare, validate_preview_doc  # noqa: E402
from research_charts.workspace_session import reset_workspace_for_tests  # noqa: E402

_DOGE = {
    "symbol": "DOGEUSDT",
    "tick_size": "0.00001",
    "qty_step": "1",
    "min_order_qty": "1",
    "min_notional_value": "5",
    "price_scale": 5,
}


@pytest.fixture
def p1hflb_env(monkeypatch, tmp_path):
    import research_charts.hlm_manual_sim_lab_v1 as lab_mod
    import research_charts.hlm_setup_registry_v1 as reg_mod
    import research_charts.workspace_session as ws_mod

    ud = tmp_path / "ud"
    preview = tmp_path / "live_preview"
    ud.mkdir(parents=True, exist_ok=True)
    preview.mkdir(parents=True, exist_ok=True)
    (ud / "sim_lab").mkdir(parents=True, exist_ok=True)
    monkeypatch.delenv("HLM_LIVE_MOCK_EXECUTION", raising=False)
    monkeypatch.setenv("HLM_LIVE_PREVIEW_ENABLED", "1")
    monkeypatch.setenv("HLM_DEV_MODE", "1")
    monkeypatch.setenv("HLM_DEV_USER_DATA_DIR", str(ud))
    monkeypatch.setenv("HLM_LIVE_PREVIEW_DATA_DIR", str(preview))
    monkeypatch.setenv("HLM_LIVE_READINESS_MOCK", "1")
    monkeypatch.setenv("HLM_LIVE_V1_POLICY", "1")
    monkeypatch.setattr(ws_mod, "USER_DATA_DIR", ud)
    monkeypatch.setattr(ws_mod, "DRAWINGS_PATH", ud / "drawings.json")
    monkeypatch.setattr(ws_mod, "SETTINGS_PATH", ud / "indicator_settings.json")
    monkeypatch.setattr(reg_mod, "_registry_path", lambda: ud / "hlm_symbol_setups.json")
    lab_mod._LAB_DIR_FN = lambda: ud / "sim_lab"
    clear_instrument_cache_for_tests()
    prime_instrument_cache("DOGEUSDT", _DOGE)
    ws = reset_workspace_for_tests()
    d = ws._trp["make_hline"](symbol="DOGEUSDT", price=float("0.05558"), created_on_timeframe="5m")
    ws.drawings.add_drawing(d)
    ws.persist_drawings()
    assign_hedge_action(ws, drawing_id=d.drawing_id, hedge_action="hedge_open_50")
    ws.persist_drawings()
    return {"ws": ws, "drawing_id": d.drawing_id}


def test_live_drag_returns_validation_and_hlm_lines_in_workspace(p1hflb_env, monkeypatch):
    monkeypatch.setattr(
        "research_charts.hlm_live_preflight_v1.fetch_linear_last_price_public",
        lambda _sym: Decimal("0.05621"),
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_preview_drag_v1.trigger_block_for_last_price",
        lambda **kwargs: None,
    )
    ws = p1hflb_env["ws"]
    prep = live_prepare(ws, {"symbol": "DOGEUSDT", "planned_long_qty": "150"})
    line = prep["preview"]["action_lines"][0]
    out = live_drag(
        ws,
        {
            "symbol": "DOGEUSDT",
            "sim_drawing_id": line["sim_drawing_id"],
            "trigger_price": "0.05584",
            "revision": prep["preview"]["revision"],
        },
    )
    assert out.get("ok") is True
    val = out.get("validation") or {}
    assert val.get("entry_valid") is True
    assert val.get("hedge_valid") is True
    assert isinstance(val.get("ready_for_start"), bool)
    assert "entry_valid" in val and "exchange_blockers" in val

    ws_snap = out.get("workspace") or {}
    assert ws_snap.get("hlm")
    hlm_lines = ws_snap["hlm"].get("lines") or []
    row = next(x for x in hlm_lines if x.get("drawing_id") == p1hflb_env["drawing_id"])
    assert round(float(row["price"]), 5) == round(0.05584, 5)
    assert out["preview"]["action_lines"][0]["trigger_price_exchange"] == "0.05584"


def test_min_notional_blocker_detail_lines_example_shape():
    preview = {
        "symbol": "DOGEUSDT",
        "exchange_blockers": ["MIN_NOTIONAL_OR_QTY_RULES"],
        "exchange_preflight": {
            "reference_price": "0.05621",
            "min_planned_long_qty": "178",
            "min_notional_value": "5",
            "lifecycle_checks": [
                {
                    "action": "hedge_open_50",
                    "qty": "75",
                    "blocks_start": True,
                    "blockers": ["below_min_notional"],
                }
            ],
        },
    }
    lines = min_notional_blocker_detail_lines(preview)
    assert len(lines) == 2
    assert "Hedge Open: 75 DOGE" in lines[0]
    assert "Minimum: 5.00 USDT" in lines[0]
    assert "178 DOGE" in lines[1]

    v = validate_preview_doc(preview)
    assert v.get("exchange_blocker_details")