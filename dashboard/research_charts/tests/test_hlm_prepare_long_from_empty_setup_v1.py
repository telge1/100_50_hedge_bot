"""PREPARE LONG from empty setup (no hedge lines) — SIM prepare + prepared overlay."""

from __future__ import annotations

import sys
from decimal import Decimal
from pathlib import Path

import pytest

DASHBOARD_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(DASHBOARD_ROOT))

from research_charts.hlm_exit_service_v1 import append_hlm_exit_overlays  # noqa: E402
from research_charts.hlm_hedge_service_v1 import hlm_status, list_hedge_lines  # noqa: E402
from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache  # noqa: E402
from research_charts.hlm_live_service_v1 import live_prepare  # noqa: E402
from research_charts.hlm_manual_sim_service_v1 import sim_prepare_entry  # noqa: E402
from research_charts.hlm_manual_sim_lab_v1 import manual_sim_reset_pending, reset_bundle  # noqa: E402
from research_charts.workspace_session import reset_workspace_for_tests  # noqa: E402

_DOGE = {
    "symbol": "DOGEUSDT",
    "tick_size": "0.00001",
    "qty_step": "1",
    "min_order_qty": "1",
    "price_scale": 5,
}


@pytest.fixture
def empty_setup_env(monkeypatch, tmp_path):
    import research_charts.hlm_manual_sim_lab_v1 as lab_mod
    import research_charts.hlm_setup_registry_v1 as reg_mod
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
    (ud / "hlm_symbol_setups.json").write_text('{"DOGEUSDT": "hlm-prepare-empty-e2e"}', encoding="utf-8")
    lab_mod._LAB_DIR_FN = lambda: ud / "sim_lab"
    clear_instrument_cache_for_tests()
    prime_instrument_cache("DOGEUSDT", _DOGE)
    setup = "hlm-prepare-empty-e2e"
    reset_bundle(symbol="DOGEUSDT", hedge_setup_id=setup, mark_idle=True)
    return reset_workspace_for_tests()


def test_prepare_long_without_hedge_lines_creates_pending_and_overlay(empty_setup_env):
    ws = empty_setup_env
    assert len(list_hedge_lines(ws, symbol="DOGEUSDT")) == 0
    body = sim_prepare_entry(
        ws,
        {
            "symbol": "DOGEUSDT",
            "order_type": "Limit",
            "qty": "500",
            "limit_price": "0.048475",
            "assumed_fill_price": "0.048475",
        },
    )
    assert body.get("ok") is True
    pe = body["pending_entry"]
    assert pe["status"] == "PREPARED_SIM"
    assert Decimal(str(pe["qty"])) == Decimal("500")
    assert pe["limit_price"] == "0.04847"

    st = hlm_status(ws, symbol="DOGEUSDT")
    assert st["mode"] == "MANUAL_LAB_PREPARED"
    assert st["position"]["long_size"] in ("0", None, "")

    ovs = append_hlm_exit_overlays([], "DOGEUSDT", ws)
    kinds = {(o.get("metadata") or {}).get("hlm_exit_kind") for o in ovs}
    assert "long_limit_prepared" in kinds
    long_ov = next(o for o in ovs if (o.get("metadata") or {}).get("hlm_exit_kind") == "long_limit_prepared")
    assert long_ov["price"] == 0.04847

    prep = live_prepare(
        ws,
        {
            "symbol": "DOGEUSDT",
            "planned_long_qty": "500",
            "entry_type": "Limit",
            "limit_price": "0.04847",
        },
    )
    assert prep.get("ok") is not False
    strat = (prep.get("preview") or {}).get("strategy") or {}
    assert str(strat.get("planned_long_qty")) == "500"


def test_prepare_long_market_without_limit_uses_reference_price(empty_setup_env, monkeypatch):
    ws = empty_setup_env
    monkeypatch.setattr(
        "research_charts.hlm_manual_sim_lab_v1._market_entry_reference_price",
        lambda _sym: Decimal("0.048500"),
    )
    body = sim_prepare_entry(
        ws,
        {"symbol": "DOGEUSDT", "order_type": "Market", "qty": "500"},
    )
    assert body.get("ok") is True
    pe = body["pending_entry"]
    assert pe["order_type"] == "Market"
    assert pe["limit_price"] is None
    assert Decimal(str(pe["assumed_fill_price"])) == Decimal("0.04850")


def test_prepare_long_after_idle_reset_tombstone(empty_setup_env):
    ws = empty_setup_env
    setup = "hlm-prepare-empty-e2e"
    assert manual_sim_reset_pending(symbol="DOGEUSDT", hedge_setup_id=setup)
    body = sim_prepare_entry(
        ws,
        {"symbol": "DOGEUSDT", "order_type": "Limit", "qty": "500", "limit_price": "0.048475"},
    )
    assert body.get("ok") is True
    assert manual_sim_reset_pending(symbol="DOGEUSDT", hedge_setup_id=setup) is False