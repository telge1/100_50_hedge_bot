"""HLM-P5A Combined BE engine and setup accounting."""

from __future__ import annotations

from decimal import Decimal

import pytest

from research_charts.hlm_combined_be_v1 import combined_be_price, compute_combined_be, net_pnl_at_price
from research_charts.hlm_position_model_v1 import HlmPositionSnapshot, utc_now_iso
from research_charts.hlm_setup_ledger_v1 import (
    HlmSetupFill,
    apply_fill,
    replay_ledger,
    replay_ledger_prefix,
)
from research_charts.hlm_simulation_accounting_v1 import (
    cycle_b_state_after_step,
    enrich_status_with_combined_be,
    fixture_doge_cycle_b,
    fixture_doge_ref_a,
    resolve_simulation_accounting,
)
from research_charts.hlm_hedge_service_v1 import hlm_status
from research_charts.workspace_session import reset_workspace_for_tests

_FC = Decimal("0.00055")


@pytest.fixture
def dev_env(monkeypatch, tmp_path):
    import research_charts.workspace_session as ws_mod
    import research_charts.hlm_setup_registry_v1 as reg_mod

    ud = tmp_path / "ud"
    ud.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("HLM_DEV_MODE", "1")
    monkeypatch.setenv("HLM_DEV_POOLS_ROOT", str(tmp_path / "pools"))
    monkeypatch.setenv("HLM_DEV_USER_DATA_DIR", str(ud))
    (tmp_path / "pools").mkdir()
    monkeypatch.setattr(ws_mod, "USER_DATA_DIR", ud)
    monkeypatch.setattr(ws_mod, "DRAWINGS_PATH", ud / "drawings.json")
    monkeypatch.setattr(ws_mod, "SETTINGS_PATH", ud / "indicator_settings.json")
    monkeypatch.setattr(reg_mod, "_registry_path", lambda: ud / "hlm_symbol_setups.json")
    return reset_workspace_for_tests()


def test_scenario_a_combined_be_exact_decimal():
    ql = Decimal("10000")
    qs = Decimal("5000")
    pl = Decimal("0.060000")
    ps = Decimal("0.058000")
    f_paid = Decimal("600") * _FC + Decimal("290") * _FC
    p_be, err = combined_be_price(
        q_l=ql,
        q_s=qs,
        p_l=pl,
        p_s=ps,
        r_gross=Decimal("0"),
        f_paid=f_paid,
        funding_net=Decimal("0"),
    )
    assert err is None
    expected = (ql * pl - qs * ps - Decimal("0") + f_paid) / (ql - qs - _FC * (ql + qs))
    assert p_be == expected.quantize(Decimal("0.00000001"))
    assert abs(p_be - Decimal("0.062000")) > Decimal("0.0001")
    net = net_pnl_at_price(
        p_be,
        q_l=ql,
        q_s=qs,
        p_l=pl,
        p_s=ps,
        r_gross=Decimal("0"),
        f_paid=f_paid,
        funding_net=Decimal("0"),
    )
    assert abs(net) < Decimal("0.0001")
    no_fee = (ql * pl - qs * ps) / (ql - qs)
    assert no_fee == Decimal("0.062000")


def test_cycle_b_step_table():
    checks = {
        3: {"short_qty": "2500", "r_gross": "7.50000000"},
        4: {"short_qty": "5000", "short_avg": "0.05600000", "r_gross": "7.50000000"},
        5: {"short_qty": "2500", "r_gross": "17.50000000"},
        6: {"short_qty": "0", "r_gross": "22.50000000", "short_avg": None},
    }
    for step, exp in checks.items():
        st = cycle_b_state_after_step(step)
        assert format(st.short_qty, "f") == exp["short_qty"]
        assert format(st.realized_gross_pnl, "f") == exp["r_gross"]
        if "short_avg" in exp:
            if exp["short_avg"] is None:
                assert st.short_avg is None
            else:
                assert format(st.short_avg, "f") == exp["short_avg"]


def test_cycle_b_after_step6_be_still_computed():
    st = cycle_b_state_after_step(6)
    assert st.long_qty == Decimal("10000")
    assert st.short_qty == Decimal("0")
    snap = HlmPositionSnapshot(
        hedge_setup_id="hlm-sim-doge-cycle",
        symbol="DOGEUSDT",
        data_source="SIMULATION",
        bias="long",
        snapshot_timestamp=utc_now_iso(),
        long_position=None,
        short_position=None,
        mark_price=Decimal("0.057000"),
        original_main_position_qty=Decimal("10000"),
        snapshot_status="active",
    )
    be = compute_combined_be(st, snap, calculated_at=utc_now_iso())
    assert be.calculation_status == "ok"
    assert be.price is not None
    assert abs(be.net_pnl_at_be or Decimal("999")) < Decimal("0.01")


def test_duplicate_execution_idempotent():
    fills = fixture_doge_ref_a()
    st = replay_ledger(fills, hedge_setup_id=fills[0].hedge_setup_id, symbol="DOGEUSDT")
    seen: set[str] = set()
    for f in fills:
        apply_fill(st, f, seen=seen)
    dup = fills[0]
    before_l = st.long_qty
    before_r = st.realized_gross_pnl
    applied = apply_fill(st, dup, seen=seen)
    assert applied is False
    assert st.long_qty == before_l
    assert st.realized_gross_pnl == before_r


def test_wrong_symbol_rejected():
    fills = fixture_doge_ref_a()
    st = replay_ledger([], hedge_setup_id="x", symbol="DOGEUSDT")
    bad = HlmSetupFill(
        hedge_setup_id="x",
        symbol="SOLUSDT",
        execution_id="bad",
        order_id=None,
        order_link_id=None,
        timestamp="t",
        side="Buy",
        position_idx=1,
        action="MAIN_LONG_OPEN",
        qty=Decimal("1"),
        fill_price=Decimal("1"),
        fee=None,
        fee_currency="USDT",
        data_source="SIMULATION",
    )
    with pytest.raises(ValueError, match="symbol"):
        apply_fill(st, bad, seen=set())


def test_mark_price_does_not_change_be(dev_env, monkeypatch):
    monkeypatch.setenv("HLM_DEV_MODE", "1")
    from research_charts.hlm_position_simulation_v1 import resolve_simulation_snapshot

    snap1 = resolve_simulation_snapshot(symbol="DOGEUSDT", hedge_setup_id="t1")
    snap2 = resolve_simulation_snapshot(symbol="DOGEUSDT", hedge_setup_id="t1")
    assert snap1 and snap2
    acct, _ = resolve_simulation_accounting(symbol="DOGEUSDT", hedge_setup_id="t1")
    be1 = compute_combined_be(acct, snap1, calculated_at=utc_now_iso())
    be2 = compute_combined_be(acct, snap2, calculated_at=utc_now_iso())
    assert be1.price == be2.price


def test_realized_profit_lowers_be():
    ql, qs = Decimal("10000"), Decimal("5000")
    pl, ps = Decimal("0.06"), Decimal("0.058")
    f_paid = ql * pl * _FC + qs * ps * _FC
    base, _ = combined_be_price(
        q_l=ql, q_s=qs, p_l=pl, p_s=ps, r_gross=Decimal("0"), f_paid=f_paid, funding_net=Decimal("0")
    )
    with_profit, _ = combined_be_price(
        q_l=ql, q_s=qs, p_l=pl, p_s=ps, r_gross=Decimal("10"), f_paid=f_paid, funding_net=Decimal("0")
    )
    assert base and with_profit and with_profit < base


def test_missing_ledger_no_be(dev_env, monkeypatch):
    monkeypatch.setenv("HLM_DEV_MODE", "1")
    st = hlm_status(dev_env, symbol="BTCUSDT")
    assert st.get("calculation_status") == "unavailable"
    assert st["pnl"]["break_even"] is None


def test_hlm_status_doge_has_combined_be(dev_env, monkeypatch):
    monkeypatch.setenv("HLM_DEV_MODE", "1")
    st = hlm_status(dev_env, symbol="DOGEUSDT")
    assert st["combined_be"]["calculation_status"] == "ok"
    assert st["pnl"]["break_even"] is not None
    assert float(st["pnl"]["fees_paid"]) > 0


def test_enrich_no_silent_zero_realized():
    st = {"symbol": "BTCUSDT", "hedge_setup_id": "x", "position": {}, "pnl": {}}
    out = enrich_status_with_combined_be(st, None)
    assert out["pnl"]["realized_hedge_pnl"] is None


def test_funding_included():
    ql, qs = Decimal("1000"), Decimal("0")
    pl = Decimal("0.1")
    f_paid = ql * pl * _FC
    base, _ = combined_be_price(
        q_l=ql, q_s=qs, p_l=pl, p_s=None, r_gross=Decimal("0"), f_paid=f_paid, funding_net=Decimal("0")
    )
    with_fund, _ = combined_be_price(
        q_l=ql, q_s=qs, p_l=pl, p_s=None, r_gross=Decimal("0"), f_paid=f_paid, funding_net=Decimal("5")
    )
    assert base and with_fund and with_fund < base