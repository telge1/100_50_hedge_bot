"""HLM-F0A Prepare Long call chain (service → status → overlays)."""

from __future__ import annotations

from decimal import Decimal

import pytest

from research_charts.hlm_exit_service_v1 import append_hlm_exit_overlays
from research_charts.hlm_manual_sim_lab_v1 import ensure_bundle
from research_charts.hlm_hedge_schema_v1 import HlmHedgeValidationError
from research_charts.hlm_hedge_service_v1 import assign_hedge_action, hlm_status
from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache
from research_charts.hlm_manual_sim_lab_v1 import reset_bundle
from research_charts.hlm_manual_sim_lab_v1 import estimate_entry
from research_charts.hlm_manual_sim_service_v1 import sim_prepare_entry
from research_charts.workspace_session import reset_workspace_for_tests

_DOGE = {
    "symbol": "DOGEUSDT",
    "tick_size": "0.00001",
    "qty_step": "1",
    "min_order_qty": "1",
    "price_scale": 5,
}

pytestmark = pytest.mark.usefixtures("_doge_tick_f0a")


@pytest.fixture
def _doge_tick_f0a():
    clear_instrument_cache_for_tests()
    prime_instrument_cache("DOGEUSDT", _DOGE)


@pytest.fixture
def dev_env(monkeypatch, tmp_path):
    import research_charts.hlm_manual_sim_lab_v1 as lab
    import research_charts.hlm_setup_registry_v1 as reg_mod
    import research_charts.workspace_session as ws_mod

    ud = tmp_path / "ud"
    ud.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("HLM_DEV_MODE", "1")
    monkeypatch.setenv("HLM_DEV_POOLS_ROOT", str(tmp_path / "pools"))
    monkeypatch.setenv("HLM_DEV_USER_DATA_DIR", str(ud))
    (tmp_path / "pools").mkdir()
    (tmp_path / "sim_lab").mkdir()
    monkeypatch.setattr(lab, "_LAB_DIR_FN", lambda: tmp_path / "sim_lab")
    monkeypatch.setattr(ws_mod, "USER_DATA_DIR", ud)
    monkeypatch.setattr(ws_mod, "DRAWINGS_PATH", ud / "drawings.json")
    monkeypatch.setattr(ws_mod, "SETTINGS_PATH", ud / "indicator_settings.json")
    monkeypatch.setattr(reg_mod, "_registry_path", lambda: ud / "hlm_symbol_setups.json")
    ws = reset_workspace_for_tests()
    setup = f"hlm-f0a-{tmp_path.name.replace('/', '_')}"
    (tmp_path / "hlm_setups").mkdir(exist_ok=True)
    reg = ud / "hlm_symbol_setups.json"
    reg.write_text('{"DOGEUSDT": "' + setup + '"}', encoding="utf-8")
    reset_bundle(symbol="DOGEUSDT", hedge_setup_id=setup)
    yield ws, setup
    reset_bundle(symbol="DOGEUSDT", hedge_setup_id=setup)


@pytest.fixture
def doge_style_lab(monkeypatch, tmp_path):
    import research_charts.hlm_manual_sim_lab_v1 as lab

    sid = f"hlm-f0a-rej-{tmp_path.name.replace('/', '_')}"
    monkeypatch.setenv("HLM_DEV_MODE", "1")
    monkeypatch.setenv("HLM_DEV_USER_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("HLM_DEV_POOLS_ROOT", str(tmp_path / "pools"))
    (tmp_path / "pools").mkdir()
    (tmp_path / "sim_lab").mkdir()
    monkeypatch.setattr(lab, "_LAB_DIR_FN", lambda: tmp_path / "sim_lab")
    reset_bundle(symbol="DOGEUSDT", hedge_setup_id=sid)
    b = ensure_bundle(symbol="DOGEUSDT", hedge_setup_id=sid)
    yield b, None
    reset_bundle(symbol="DOGEUSDT", hedge_setup_id=sid)


def _hedge_open_line(ws, price: str = "0.05800"):
    trp = ws._trp
    d = trp["make_hline"](symbol="DOGEUSDT", price=float(price), created_on_timeframe="5m")
    ws.drawings.add_drawing(d)
    ws.persist_drawings()
    assign_hedge_action(ws, drawing_id=d.drawing_id, hedge_action="hedge_open_50")
    return d


def test_estimate_normalizes_doge_tick():
    est = estimate_entry(symbol="DOGEUSDT", qty=Decimal("1000"), price=Decimal("0.057913"))
    assert est["ok"] is True
    assert est["order_price"] == "0.05791"
    assert est["price_normalized"] is True


def test_prepare_long_chain_isolates_scenario_and_draws_overlays(dev_env, monkeypatch):
    monkeypatch.setenv("HLM_DEV_MODE", "1")
    ws, _setup = dev_env
    _hedge_open_line(ws, "0.05800")
    body = sim_prepare_entry(
        ws,
        {
            "symbol": "DOGEUSDT",
            "order_type": "Limit",
            "qty": "1000",
            "limit_price": "0.057913",
            "assumed_fill_price": "0.057913",
        },
    )
    assert body.get("ok") is True
    pe = body["pending_entry"]
    assert pe["status"] == "PREPARED_SIM"
    assert pe["limit_price"] == "0.05791"

    st = hlm_status(ws, symbol="DOGEUSDT")
    assert st["mode"] == "MANUAL_LAB_PREPARED"
    assert st["position"]["long_size"] == "0"
    assert Decimal(st["pnl"]["total_net_pnl"]) == 0
    assert st["combined_be"]["calculation_status"] == "projected"
    assert st["combined_be"]["price"] is not None

    ovs = append_hlm_exit_overlays([], "DOGEUSDT", ws)
    kinds = {(o.get("metadata") or {}).get("hlm_exit_kind") for o in ovs}
    assert "long_limit_prepared" in kinds
    assert "projected_combined_be" in kinds
    long_ov = next(o for o in ovs if (o.get("metadata") or {}).get("hlm_exit_kind") == "long_limit_prepared")
    assert long_ov["price"] == 0.05791
    assert (long_ov.get("metadata") or {}).get("hlm_pending_entry") is True


def test_prepare_rejects_zero_qty(doge_style_lab):
    b, _ws = doge_style_lab
    with pytest.raises(HlmHedgeValidationError):
        from research_charts.hlm_manual_sim_lab_v1 import prepare_entry

        prepare_entry(
            b,
            order_type="Limit",
            qty=Decimal("0"),
            limit_price=Decimal("0.06"),
            assumed_fill_price=Decimal("0.06"),
        )