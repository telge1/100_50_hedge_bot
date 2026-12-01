"""HLM-F0D — manual sim fill call chain (API → ledger → status → overlays)."""

from __future__ import annotations

from decimal import Decimal

import pytest

from research_charts.hlm_exit_service_v1 import append_hlm_exit_overlays
from research_charts.hlm_hedge_schema_v1 import HlmHedgeValidationError
from research_charts.hlm_hedge_service_v1 import assign_hedge_action, hlm_status
from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache
from research_charts.hlm_manual_sim_lab_v1 import ensure_bundle, reset_bundle
from research_charts.hlm_manual_sim_service_v1 import sim_entry_fill, sim_line_fill, sim_prepare_entry
from research_charts.workspace_session import reset_workspace_for_tests

_DOGE = {
    "symbol": "DOGEUSDT",
    "tick_size": "0.00001",
    "qty_step": "1",
    "min_order_qty": "1",
    "price_scale": 5,
}


@pytest.fixture
def f0d_env(monkeypatch, tmp_path):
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
    setup = f"hlm-f0d-{tmp_path.name.replace('/', '_')}"
    (ud / "hlm_symbol_setups.json").write_text(f'{{"DOGEUSDT": "{setup}"}}', encoding="utf-8")
    clear_instrument_cache_for_tests()
    prime_instrument_cache("DOGEUSDT", _DOGE)
    reset_bundle(symbol="DOGEUSDT", hedge_setup_id=setup)
    ws = reset_workspace_for_tests()
    yield ws, setup
    reset_bundle(symbol="DOGEUSDT", hedge_setup_id=setup)


def _hline(ws, price: str, action: str, direction: str | None = None):
    trp = ws._trp
    d = trp["make_hline"](symbol="DOGEUSDT", price=float(price), created_on_timeframe="5m")
    ws.drawings.add_drawing(d)
    ws.persist_drawings()
    assign_hedge_action(
        ws,
        drawing_id=d.drawing_id,
        hedge_action=action,
        trigger_direction=direction,
    )
    return d


def _overlay_kinds(ws) -> set[str]:
    return {(o.get("metadata") or {}).get("hlm_exit_kind") for o in append_hlm_exit_overlays([], "DOGEUSDT", ws)}


def test_f0d_user_fill_sequence_api_chain(f0d_env):
    ws, setup = f0d_env
    sim_prepare_entry(
        ws,
        {
            "symbol": "DOGEUSDT",
            "order_type": "Limit",
            "qty": "1000",
            "limit_price": "0.05775",
            "assumed_fill_price": "0.05775",
        },
    )
    kinds_prep = _overlay_kinds(ws)
    assert "long_limit_prepared" in kinds_prep
    assert "actual_long_avg" not in kinds_prep

    sim_entry_fill(ws, {"symbol": "DOGEUSDT"})
    st = hlm_status(ws, symbol="DOGEUSDT")
    assert Decimal(st["position"]["long_size"]) == Decimal("1000")
    assert Decimal(st["position"]["short_size"] or 0) == 0
    assert "actual_long_avg" in _overlay_kinds(ws)
    assert "long_limit_prepared" not in _overlay_kinds(ws)

    d_open = _hline(ws, "0.05736", "hedge_open_50")
    sim_line_fill(ws, {"symbol": "DOGEUSDT", "drawing_id": d_open.drawing_id, "fill_price": "0.05736"})
    st = hlm_status(ws, symbol="DOGEUSDT")
    assert Decimal(st["position"]["short_size"]) == Decimal("500")
    kinds = _overlay_kinds(ws)
    assert "combined_be" in kinds
    assert "actual_short_avg" in kinds
    assert "projected_combined_be" not in kinds

    d_close_dn = _hline(ws, "0.05641", "hedge_close_25", "down")
    sim_line_fill(ws, {"symbol": "DOGEUSDT", "drawing_id": d_close_dn.drawing_id, "fill_price": "0.05641"})
    assert ensure_bundle(symbol="DOGEUSDT", hedge_setup_id=setup).accounting.short_qty == Decimal("250")

    d_re = _hline(ws, "0.05611", "re_hedge_50")
    sim_line_fill(ws, {"symbol": "DOGEUSDT", "drawing_id": d_re.drawing_id, "fill_price": "0.05611"})
    assert ensure_bundle(symbol="DOGEUSDT", hedge_setup_id=setup).accounting.short_qty == Decimal("500")

    d_close_up = _hline(ws, "0.05670", "hedge_close_25", "up")
    sim_line_fill(ws, {"symbol": "DOGEUSDT", "drawing_id": d_close_up.drawing_id, "fill_price": "0.05670"})
    assert ensure_bundle(symbol="DOGEUSDT", hedge_setup_id=setup).accounting.short_qty == Decimal("250")

    meta = ws.drawings.get_drawing(d_close_up.drawing_id).metadata or {}
    assert meta.get("execution_status") in ("REARMED", "DRAFT")


def test_long_limit_overlay_fill_via_hlm_exit_kind(f0d_env):
    ws, _setup = f0d_env
    sim_prepare_entry(
        ws,
        {
            "symbol": "DOGEUSDT",
            "order_type": "Limit",
            "qty": "500",
            "limit_price": "0.06000",
            "assumed_fill_price": "0.06000",
        },
    )
    sim_line_fill(
        ws,
        {
            "symbol": "DOGEUSDT",
            "hlm_exit_kind": "long_limit_prepared",
            "fill_price": "0.06000",
            "hlm_pending_entry": True,
        },
    )
    st = hlm_status(ws, symbol="DOGEUSDT")
    assert Decimal(st["position"]["long_size"]) == Decimal("500")


def test_display_overlay_blocked(f0d_env):
    ws, _setup = f0d_env
    with pytest.raises(HlmHedgeValidationError, match="display-only"):
        sim_line_fill(ws, {"symbol": "DOGEUSDT", "hlm_exit_kind": "combined_be", "fill_price": "0.06"})