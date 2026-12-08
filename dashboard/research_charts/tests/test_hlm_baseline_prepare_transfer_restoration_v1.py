"""Baseline prepare transfer — entry-only prepare then chart hedges → full_hedge action_lines."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

DASHBOARD_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(DASHBOARD_ROOT))

from research_charts.hlm_hedge_service_v1 import assign_hedge_action  # noqa: E402
from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache  # noqa: E402
from research_charts.hlm_live_preview_sync_v1 import live_prepare_requires_full_transfer  # noqa: E402
from research_charts.hlm_live_service_v1 import live_prepare, live_validate  # noqa: E402
from research_charts.hlm_live_store_v1 import load_preview, resolve_live_preview_dir  # noqa: E402
from research_charts.hlm_manual_sim_service_v1 import sim_prepare_entry  # noqa: E402
from research_charts.workspace_session import reset_workspace_for_tests  # noqa: E402

_DOGE = {
    "symbol": "DOGEUSDT",
    "tick_size": "0.00001",
    "qty_step": "1",
    "min_order_qty": "1",
    "price_scale": 5,
}


@pytest.fixture
def transfer_env(monkeypatch, tmp_path):
    import research_charts.hlm_manual_sim_lab_v1 as lab_mod
    import research_charts.hlm_setup_registry_v1 as reg_mod
    import research_charts.hlm_safe_reset_setup_v1 as safe_mod
    import research_charts.workspace_session as ws_mod

    ud = tmp_path / "ud"
    preview = tmp_path / "live_preview"
    for p in (ud, preview, ud / "sim_lab"):
        p.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("HLM_LIVE_PREVIEW_ENABLED", "1")
    monkeypatch.setenv("HLM_SIM_ENABLED", "1")
    monkeypatch.setenv("HLM_DEV_USER_DATA_DIR", str(ud))
    monkeypatch.setenv("HLM_LIVE_PREVIEW_DATA_DIR", str(preview))
    monkeypatch.setenv("HLM_LIVE_READINESS_MOCK", "1")
    monkeypatch.setattr(ws_mod, "USER_DATA_DIR", ud)
    monkeypatch.setattr(ws_mod, "DRAWINGS_PATH", ud / "drawings.json")
    monkeypatch.setattr(ws_mod, "SETTINGS_PATH", ud / "indicator_settings.json")
    monkeypatch.setattr(reg_mod, "_registry_path", lambda: ud / "hlm_symbol_setups.json")
    setup = "hlm-baseline-transfer-e2e"
    (ud / "hlm_symbol_setups.json").write_text(f'{{"DOGEUSDT": "{setup}"}}', encoding="utf-8")
    lab_mod._LAB_DIR_FN = lambda: ud / "sim_lab"

    def _flat_gate(**_kwargs):
        return {"ok": True, "blockers": [], "long_size": "0", "short_size": "0"}

    monkeypatch.setattr(safe_mod, "assess_safe_reset_flat_gate", _flat_gate)
    clear_instrument_cache_for_tests()
    prime_instrument_cache("DOGEUSDT", _DOGE)
    ws = reset_workspace_for_tests()
    return ws


def _hline(ws, action: str, price: float, direction: str, *, lane: str = "live") -> str:
    d = ws._trp["make_hline"](symbol="DOGEUSDT", price=float(price), created_on_timeframe="5m")
    ws.drawings.add_drawing(d)
    ws.persist_drawings()
    assign_hedge_action(
        ws,
        drawing_id=d.drawing_id,
        hedge_action=action,
        trigger_direction=direction,
        drawing_lane=lane,
    )
    ws.persist_drawings()
    return d.drawing_id


def test_entry_only_prepare_then_chart_hedges_use_full_transfer(transfer_env, monkeypatch):
    monkeypatch.setattr(
        "research_charts.hlm_live_preflight_v1.fetch_linear_last_price_public",
        lambda _sym: __import__("decimal").Decimal("0.05"),
    )
    ws = transfer_env
    sim_prepare_entry(
        ws,
        {
            "symbol": "DOGEUSDT",
            "order_type": "Limit",
            "qty": "500",
            "limit_price": "0.048475",
        },
    )
    prep = live_prepare(
        ws,
        {
            "symbol": "DOGEUSDT",
            "planned_long_qty": "500",
            "entry_type": "Limit",
            "limit_price": "0.04847",
            "force_refresh": True,
        },
    )
    assert prep["preview"]["strategy"]["preparation_mode"] == "entry_only"
    assert prep["preview"]["action_lines"] == []

    _hline(ws, "initial_long_tp", 0.062, "up")
    _hline(ws, "hedge_open_50", 0.0512, "down")
    _hline(ws, "hedge_close_25", 0.0555, "down")
    _hline(ws, "re_hedge_50", 0.0508, "down")

    existing = prep["preview"]
    body = {
        "symbol": "DOGEUSDT",
        "planned_long_qty": "500",
        "entry_type": "Limit",
        "limit_price": "0.04847",
        "force_refresh": False,
    }
    assert live_prepare_requires_full_transfer(ws, existing, body, symbol="DOGEUSDT") is True

    full = live_prepare(ws, body)
    prev = full["preview"]
    sid = prev["live_setup_id"]
    assert prev["strategy"]["preparation_mode"] == "full_hedge"
    assert len(prev["action_lines"]) == 3
    actions = {ln["hedge_action"] for ln in prev["action_lines"]}
    assert actions == {"hedge_open_50", "hedge_close_25", "re_hedge_50"}
    assert prev["strategy"].get("initial_long_tp_price") is not None

    root = resolve_live_preview_dir()
    disk = load_preview("DOGEUSDT", sid, root=root)
    assert disk["sync_state"]["status"] == "SYNCED"
    assert len(disk["action_lines"]) == 3

    val = live_validate({"symbol": "DOGEUSDT"}, session=ws)
    assert val["hedge_valid"] is True


def test_scalar_patch_after_full_hedge_prepare_and_sync(transfer_env, monkeypatch):
    """Trading-box qty/limit/offset after full_hedge — scalar prepare + FULL sync (canonical UI path)."""
    from research_charts.hlm_live_preview_sync_v1 import live_prepare_requires_full_transfer  # noqa: E402
    from research_charts.hlm_live_service_v1 import live_preview_sync  # noqa: E402

    monkeypatch.setattr(
        "research_charts.hlm_live_preflight_v1.fetch_linear_last_price_public",
        lambda _sym: __import__("decimal").Decimal("0.05"),
    )
    ws = transfer_env
    sim_prepare_entry(
        ws,
        {
            "symbol": "DOGEUSDT",
            "order_type": "Limit",
            "qty": "500",
            "limit_price": "0.048475",
        },
    )
    live_prepare(
        ws,
        {
            "symbol": "DOGEUSDT",
            "planned_long_qty": "500",
            "entry_type": "Limit",
            "limit_price": "0.04847",
            "force_refresh": True,
        },
    )
    _hline(ws, "initial_long_tp", 0.062, "up")
    _hline(ws, "hedge_open_50", 0.0512, "down")
    _hline(ws, "hedge_close_25", 0.0555, "down")
    _hline(ws, "re_hedge_50", 0.0508, "down")
    existing = live_prepare(
        ws,
        {
            "symbol": "DOGEUSDT",
            "planned_long_qty": "500",
            "entry_type": "Limit",
            "limit_price": "0.04847",
            "force_refresh": False,
        },
    )["preview"]
    assert existing["strategy"]["preparation_mode"] == "full_hedge"
    assert len(existing["action_lines"]) == 3

    scalar_body = {
        "symbol": "DOGEUSDT",
        "planned_long_qty": "480",
        "entry_type": "Limit",
        "limit_price": "0.04847",
        "close_rest_offset_pct": "0.35",
        "force_refresh": False,
    }
    assert live_prepare_requires_full_transfer(ws, existing, scalar_body, symbol="DOGEUSDT") is False
    prep = live_prepare(ws, scalar_body)
    assert prep["preview"]["strategy"]["planned_long_qty"] == "480"
    synced = live_preview_sync({"symbol": "DOGEUSDT"}, session=ws)
    assert synced["preview"]["strategy"]["planned_long_qty"] == "480"
    assert str(synced["preview"]["strategy"].get("close_rest_offset_pct") or "").startswith("0.35")