"""Canonical prepare — trading-box qty 400→500 patches preview without full transfer."""

from __future__ import annotations

import sys
from decimal import Decimal
from pathlib import Path

import pytest

DASHBOARD_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(DASHBOARD_ROOT))

from research_charts.hlm_hedge_service_v1 import assign_hedge_action  # noqa: E402
from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache  # noqa: E402
from research_charts.hlm_live_service_v1 import live_prepare, live_validate  # noqa: E402
from research_charts.hlm_manual_sim_service_v1 import sim_prepare_entry  # noqa: E402
from research_charts.hlm_live_store_v1 import load_preview, resolve_live_preview_dir  # noqa: E402
from research_charts.hlm_setup_registry_v1 import setup_id_for_symbol  # noqa: E402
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
def qty_sync_env(monkeypatch, tmp_path):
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

    def _line(action: str, price: float, direction: str) -> str:
        d = ws._trp["make_hline"](symbol="DOGEUSDT", price=float(price), created_on_timeframe="5m")
        ws.drawings.add_drawing(d)
        ws.persist_drawings()
        assign_hedge_action(
            ws, drawing_id=d.drawing_id, hedge_action=action, trigger_direction=direction, drawing_lane="live"
        )
        ws.persist_drawings()
        return d.drawing_id

    _line("hedge_open_50", 0.04262, "down")
    _line("hedge_close_25", 0.04400, "down")
    _line("re_hedge_50", 0.04407, "down")
    return {"ws": ws}


def test_prepare_patches_planned_qty_and_hedge_fractions(qty_sync_env, monkeypatch):
    monkeypatch.setattr(
        "research_charts.hlm_live_preflight_v1.fetch_linear_last_price_public",
        lambda _sym: Decimal("0.04450"),
    )
    ws = qty_sync_env["ws"]
    sim_prepare_entry(
        ws,
        {"symbol": "DOGEUSDT", "qty": "400", "order_type": "Limit", "limit_price": "0.04447"},
    )
    prep1 = live_prepare(
        ws,
        {
            "symbol": "DOGEUSDT",
            "planned_long_qty": "400",
            "entry_type": "Limit",
            "limit_price": "0.04447",
            "force_refresh": False,
        },
    )
    assert prep1["preview"]["strategy"]["planned_long_qty"] == "400"
    rev1 = int(prep1["preview"]["revision"])

    prep2 = live_prepare(
        ws,
        {
            "symbol": "DOGEUSDT",
            "planned_long_qty": "500",
            "entry_type": "Limit",
            "limit_price": "0.04447",
            "force_refresh": False,
        },
    )
    prev = prep2["preview"]
    assert int(prev["revision"]) > rev1
    assert prev["strategy"]["planned_long_qty"] == "500"
    sid = prev["live_setup_id"]
    disk = load_preview("DOGEUSDT", sid, root=resolve_live_preview_dir())
    assert disk["strategy"]["planned_long_qty"] == "500"

    open_row = next(r for r in prev["order_plan"] if r["action"] == "hedge_open_50")
    tp_row = next(r for r in prev["order_plan"] if r["action"] == "hedge_close_25")
    rh_row = next(r for r in prev["order_plan"] if r["action"] == "re_hedge_50")
    assert open_row["qty_rule"] == "0.5 * 500"
    assert tp_row["qty_rule"] == "0.25 * 500"
    assert "500" in rh_row["qty_rule"]
    re_line = next(ln for ln in prev["action_lines"] if ln["hedge_action"] == "re_hedge_50")
    assert re_line["trigger_price_exchange"] == "0.04407"
    assert int(Decimal("125") * Decimal("0.04407") * 100000) == int(Decimal("5.50875") * 100000)

    val = live_validate({"symbol": "DOGEUSDT"}, session=ws)
    assert val["preview"]["strategy"]["planned_long_qty"] == "500"

    from research_charts.hlm_manual_sim_lab_v1 import ensure_bundle

    bundle = ensure_bundle(symbol="DOGEUSDT", hedge_setup_id=setup_id_for_symbol("DOGEUSDT"))
    assert bundle.pending_entry is not None
    assert bundle.pending_entry["qty"] == "400", "REAL prepare must not mutate SIM pending_entry qty (P0/P2 isolation)"