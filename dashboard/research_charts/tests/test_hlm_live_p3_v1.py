"""HLM LIVE-P3 conditional order preparation (mock exchange)."""

from __future__ import annotations

from decimal import Decimal

import pytest

from research_charts.hlm_hedge_service_v1 import assign_hedge_action
from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache
from research_charts.hlm_live_conditional_prepare_v1 import prepare_sell_stop_market_conditional
from research_charts.hlm_live_exchange_snapshot_v1 import fixture_snapshot
from research_charts.hlm_live_hedge_line_drag_sync_v1 import prepare_hedge_line_cancel_replace
from research_charts.hlm_live_mock_exchange_v1 import MockExchangeSpy, assert_exchange_writes_zero
from research_charts.hlm_live_order_prepare_v1 import rebuild_order_preparation
from research_charts.hlm_live_qty_state_v1 import resolve_action_qty
from research_charts.hlm_live_service_v1 import live_prepare, live_reprepare_orders, live_start
from research_charts.workspace_session import reset_workspace_for_tests

_DOGE = {"symbol": "DOGEUSDT", "tick_size": "0.00001", "qty_step": "1", "min_order_qty": "1", "price_scale": 5}


@pytest.fixture
def p3_env(monkeypatch, tmp_path):
    import research_charts.hlm_manual_sim_lab_v1 as lab_mod
    import research_charts.hlm_setup_registry_v1 as reg_mod
    import research_charts.workspace_session as ws_mod

    ud = tmp_path / "ud"
    preview = tmp_path / "live_preview"
    ud.mkdir(parents=True)
    preview.mkdir(parents=True)
    monkeypatch.setenv("HLM_LIVE_PREVIEW_ENABLED", "1")
    monkeypatch.setenv("HLM_DEV_MODE", "1")
    monkeypatch.setenv("HLM_DEV_USER_DATA_DIR", str(ud))
    monkeypatch.setenv("HLM_LIVE_PREVIEW_DATA_DIR", str(preview))
    monkeypatch.setenv("HLM_LIVE_READINESS_MOCK", "1")
    monkeypatch.setattr(ws_mod, "USER_DATA_DIR", ud)
    monkeypatch.setattr(ws_mod, "DRAWINGS_PATH", ud / "drawings.json")
    monkeypatch.setattr(ws_mod, "SETTINGS_PATH", ud / "indicator_settings.json")
    monkeypatch.setattr(reg_mod, "_registry_path", lambda: ud / "hlm_symbol_setups.json")
    lab_mod._LAB_DIR_FN = lambda: ud / "sim_lab"
    clear_instrument_cache_for_tests()
    prime_instrument_cache("DOGEUSDT", _DOGE)
    ws = reset_workspace_for_tests()
    for i, (act, px, d) in enumerate(
        [
            ("hedge_open_50", 0.09, "down"),
            ("hedge_close_25", 0.11, "up"),
            ("re_hedge_50", 0.085, "down"),
        ]
    ):
        drow = ws._trp["make_hline"](symbol="DOGEUSDT", price=px, created_on_timeframe="5m")
        ws.drawings.add_drawing(drow)
        assign_hedge_action(ws, drawing_id=drow.drawing_id, hedge_action=act, trigger_direction=d)
    return ws


def test_initial_hedge_qty_long100_short0(p3_env):
    snap = fixture_snapshot(symbol="DOGEUSDT", planned_q0=Decimal("100"), variant="B", short_qty=Decimal("0"))
    q = resolve_action_qty(hedge_action="hedge_open_50", trigger_direction="down", snap=snap)
    assert q.ok and q.qty == Decimal("50")


def test_re_hedge_25_to_50(p3_env):
    snap = fixture_snapshot(symbol="DOGEUSDT", planned_q0=Decimal("100"), variant="B", short_qty=Decimal("25"))
    q = resolve_action_qty(hedge_action="re_hedge_50", trigger_direction="down", snap=snap)
    assert q.ok and q.qty == Decimal("25")


def test_re_hedge_at_50_blocked(p3_env):
    snap = fixture_snapshot(symbol="DOGEUSDT", planned_q0=Decimal("100"), variant="B", short_qty=Decimal("50"))
    q = resolve_action_qty(hedge_action="re_hedge_50", trigger_direction="down", snap=snap)
    assert not q.ok


def test_close_25_insufficient_short(p3_env):
    snap = fixture_snapshot(symbol="DOGEUSDT", planned_q0=Decimal("100"), variant="B", short_qty=Decimal("10"))
    q = resolve_action_qty(hedge_action="hedge_close_25", trigger_direction="down", snap=snap)
    assert not q.ok


def test_conditional_prepare_parameters(p3_env):
    out = prepare_sell_stop_market_conditional(
        symbol="DOGEUSDT",
        live_setup_id="hlm-doge-live",
        live_line_ref="ll-abc",
        revision=1,
        hedge_action="hedge_open_50",
        trigger_price=Decimal("0.09"),
        trigger_direction="down",
        qty=Decimal("50"),
    )
    assert out.get("ok") is True
    assert out.get("prepare_only") is True
    body = out["body"]
    assert body["category"] == "linear"
    assert body["positionIdx"] == 2
    assert body["triggerDirection"] == 2
    assert body["side"] == "Sell"
    assert "hlm-setup:" in out["order_link_id"]


def test_full_preview_preparation_locked_start(p3_env):
    prep = live_prepare(p3_env, {"symbol": "DOGEUSDT", "planned_long_qty": "100", "readiness_variant": "B"})
    prev = prep["preview"]
    assert prev.get("prepared_orders")
    assert prev.get("order_state_matrix")
    assert all(row.get("prepare_only") for row in prev["prepared_orders"])
    rep = live_reprepare_orders(
        {
            "symbol": "DOGEUSDT",
            "mock_long_qty": "100",
            "mock_short_qty": "0",
            "readiness_variant": "B",
        }
    )
    assert rep.get("exchange_writes") == 0
    sj = live_start({"symbol": "DOGEUSDT"})
    assert sj.get("blocked") is True
    spy = MockExchangeSpy()
    assert_exchange_writes_zero(spy)


def test_cr_prepare_not_amend(p3_env):
    prep = live_prepare(p3_env, {"symbol": "DOGEUSDT", "planned_long_qty": "100"})
    prev = prep["preview"]
    line = prev["action_lines"][0]
    snap = fixture_snapshot(symbol="DOGEUSDT", planned_q0=Decimal("100"), variant="B", short_qty=Decimal("0"))
    cr = prepare_hedge_line_cancel_replace(
        preview=prev,
        line=line,
        old_trigger=Decimal(str(line["trigger_price_exchange"])),
        new_trigger=Decimal("0.08888"),
        snap=snap,
    )
    assert cr.get("not_mlb_amend_limit") is True
    assert cr.get("exchange_writes") == 0


def test_close_rest_ki003_blocked(p3_env):
    ws = p3_env
    d = ws._trp["make_hline"](symbol="DOGEUSDT", price=0.12, created_on_timeframe="5m")
    ws.drawings.add_drawing(d)
    assign_hedge_action(ws, drawing_id=d.drawing_id, hedge_action="hedge_close_rest", trigger_direction="up")
    prep = live_prepare(ws, {"symbol": "DOGEUSDT", "planned_long_qty": "100", "force_refresh": True})
    row = next(r for r in prep["preview"]["prepared_orders"] if r.get("action") == "hedge_close_rest")
    assert row.get("ok") is False
    assert "KI-003" in str(row.get("error")) or "KI-003" in str(row.get("safety_blockers"))


def test_idempotent_reprepare_same_revision(p3_env):
    prep1 = live_prepare(p3_env, {"symbol": "DOGEUSDT", "planned_long_qty": "100"})
    keys1 = [r.get("idempotency_key") for r in prep1["preview"]["prepared_orders"] if r.get("idempotency_key")]
    prep2 = live_prepare(p3_env, {"symbol": "DOGEUSDT", "planned_long_qty": "100"})
    assert prep2.get("idempotent") is True
    keys2 = [r.get("idempotency_key") for r in prep2["preview"]["prepared_orders"] if r.get("idempotency_key")]
    assert keys1 == keys2