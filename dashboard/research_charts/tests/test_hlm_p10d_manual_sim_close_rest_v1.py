"""HLM-LIVE-P10D — Manual SIM hedge_close_rest with V1 policy."""

from __future__ import annotations

from decimal import Decimal

import pytest

from research_charts.hlm_hedge_schema_v1 import DIRECTION_UP, HlmHedgeValidationError
from research_charts.hlm_instrument_precision_v1 import prime_instrument_cache
from research_charts.hlm_manual_sim_lab_v1 import (
    ensure_bundle,
    ingest_manual_sim_fill,
    reset_bundle,
    sim_hedge_close_25_confirmed_in_cycle,
)
from research_charts.hlm_setup_actions_v1 import HEDGE_CLOSE_25, HEDGE_OPEN_50, RE_HEDGE_50

DOGE_META = {
    "symbol": "DOGEUSDT",
    "tick_size": "0.00001",
    "qty_step": "1",
    "min_order_qty": "1",
    "price_scale": 5,
}

Q0 = Decimal("400")


@pytest.fixture
def p10d_setup(tmp_path):
    sid = f"hlm-p10d-{tmp_path.name.replace('/', '_')}"
    reset_bundle(symbol="DOGEUSDT", hedge_setup_id=sid)
    yield sid
    reset_bundle(symbol="DOGEUSDT", hedge_setup_id=sid)


@pytest.fixture
def p10d_env(monkeypatch, tmp_path):
    monkeypatch.setenv("HLM_DEV_MODE", "1")
    monkeypatch.setenv("HLM_DEV_USER_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("HLM_DEV_POOLS_ROOT", "/home/telgenbuescher/projects/orders_hlm_dev")
    monkeypatch.setenv("HLM_LIVE_V1_POLICY", "1")
    prime_instrument_cache("DOGEUSDT", DOGE_META)
    import research_charts.hlm_manual_sim_lab_v1 as lab

    monkeypatch.setattr(lab, "_LAB_DIR_FN", lambda: tmp_path / "sim_lab")
    (tmp_path / "sim_lab").mkdir()
    yield


def _bundle(setup_id: str):
    return ensure_bundle(symbol="DOGEUSDT", hedge_setup_id=setup_id)


def _fill(setup_id: str, action: str, px: str, *, direction: str | None = None, qty: Decimal | None = None):
    b = _bundle(setup_id)
    return ingest_manual_sim_fill(
        bundle=b,
        hedge_action=action,
        fill_price=Decimal(px),
        qty=qty,
        partial=False,
        drawing_id=None,
        line_price=Decimal(px),
        line_execution_status="DRAFT",
        repeat_pair=action in ("hedge_close_25", "re_hedge_50"),
        trigger_direction=direction,
    )


def test_a_normal_cycle_short_zero(p10d_env, p10d_setup):
    _fill(p10d_setup, "main_long_open", "0.06000", qty=Q0)
    _fill(p10d_setup, "hedge_open_50", "0.05800")
    b = _bundle(p10d_setup)
    assert b.accounting.short_qty == Decimal("200")
    _fill(p10d_setup, "hedge_close_25", "0.05750", direction="down")
    b = _bundle(p10d_setup)
    assert b.accounting.short_qty == Decimal("100")
    assert sim_hedge_close_25_confirmed_in_cycle(b.fills) is True
    _fill(p10d_setup, "hedge_close_rest", "0.05850", direction=DIRECTION_UP)
    b = _bundle(p10d_setup)
    assert b.accounting.short_qty == Decimal("0")
    assert b.accounting.short_avg is None


def test_b_close_rest_before_close_25_blocked(p10d_env, p10d_setup):
    _fill(p10d_setup, "main_long_open", "0.06000", qty=Q0)
    _fill(p10d_setup, "hedge_open_50", "0.05800")
    with pytest.raises(HlmHedgeValidationError, match="first_close_25_required"):
        _fill(p10d_setup, "hedge_close_rest", "0.05850", direction=DIRECTION_UP)


def test_c_re_hedge_requires_fresh_close_25(p10d_env, p10d_setup):
    _fill(p10d_setup, "main_long_open", "0.06000", qty=Q0)
    _fill(p10d_setup, "hedge_open_50", "0.05800")
    _fill(p10d_setup, "hedge_close_25", "0.05750", direction="down")
    _fill(p10d_setup, "re_hedge_50", "0.05650")
    b = _bundle(p10d_setup)
    assert b.accounting.short_qty == Decimal("200")
    assert sim_hedge_close_25_confirmed_in_cycle(b.fills) is False
    with pytest.raises(HlmHedgeValidationError, match="first_close_25_required"):
        _fill(p10d_setup, "hedge_close_rest", "0.05850", direction=DIRECTION_UP)
    _fill(p10d_setup, "hedge_close_25", "0.05780", direction=DIRECTION_UP)
    _fill(p10d_setup, "hedge_close_rest", "0.05850", direction=DIRECTION_UP)
    b = _bundle(p10d_setup)
    assert b.accounting.short_qty == Decimal("0")


def test_d_no_short_no_extra_fill(p10d_env, p10d_setup):
    _fill(p10d_setup, "main_long_open", "0.06000", qty=Q0)
    _fill(p10d_setup, "hedge_open_50", "0.05800")
    _fill(p10d_setup, "hedge_close_25", "0.05750", direction="down")
    _fill(p10d_setup, "hedge_close_rest", "0.05850", direction=DIRECTION_UP)
    b = _bundle(p10d_setup)
    n_fills = len(b.fills)
    with pytest.raises(HlmHedgeValidationError, match="no_short"):
        _fill(p10d_setup, "hedge_close_rest", "0.05860", direction=DIRECTION_UP)
    b2 = _bundle(p10d_setup)
    assert len(b2.fills) == n_fills


def test_cycle_flag_resets_on_open_and_rehedge():
    from research_charts.hlm_setup_ledger_v1 import HlmSetupFill

    fills = [
        HlmSetupFill(
            hedge_setup_id="x",
            symbol="DOGEUSDT",
            execution_id="1",
            order_id=None,
            order_link_id=None,
            timestamp="t",
            side="Sell",
            position_idx=2,
            action=HEDGE_OPEN_50,
            qty=Decimal("200"),
            fill_price=Decimal("0.05"),
            fee=None,
            fee_currency="USDT",
            data_source="SIMULATION",
        ),
        HlmSetupFill(
            hedge_setup_id="x",
            symbol="DOGEUSDT",
            execution_id="2",
            order_id=None,
            order_link_id=None,
            timestamp="t",
            side="Buy",
            position_idx=2,
            action=HEDGE_CLOSE_25,
            qty=Decimal("100"),
            fill_price=Decimal("0.05"),
            fee=None,
            fee_currency="USDT",
            data_source="SIMULATION",
        ),
        HlmSetupFill(
            hedge_setup_id="x",
            symbol="DOGEUSDT",
            execution_id="3",
            order_id=None,
            order_link_id=None,
            timestamp="t",
            side="Sell",
            position_idx=2,
            action=RE_HEDGE_50,
            qty=Decimal("100"),
            fill_price=Decimal("0.05"),
            fee=None,
            fee_currency="USDT",
            data_source="SIMULATION",
        ),
    ]
    assert sim_hedge_close_25_confirmed_in_cycle(fills) is False