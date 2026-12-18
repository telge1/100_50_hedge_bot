"""HLM-P6E — expected exit P&L projection (Decimal)."""

from __future__ import annotations

from decimal import Decimal

import pytest

from research_charts.hlm_combined_be_v1 import combined_be_price, net_pnl_at_price
from research_charts.hlm_expected_exit_pnl_v1 import (
    enrich_status_with_expected_exit_pnl,
    expected_net_pnl_at_exits,
    exit_closing_fees,
)


def _ref_screenshot_case() -> None:
    q_l = Decimal("10000")
    q_s = Decimal("5000")
    p_l = Decimal("0.06")
    p_s = Decimal("0.058")
    f_paid = Decimal("0.4895")
    r_gross = Decimal("0")
    funding = Decimal("0")
    long_tp = Decimal("0.06270008647071497")
    short_sl = Decimal("0.06268769904060961")
    long_pnl, short_pnl, f_exit, net = expected_net_pnl_at_exits(
        q_l=q_l,
        q_s=q_s,
        p_l=p_l,
        p_s=p_s,
        long_exit=long_tp,
        short_exit=short_sl,
        r_gross=r_gross,
        f_paid=f_paid,
        funding_net=funding,
    )
    assert abs(long_pnl - Decimal("27.0008647071497")) < Decimal("1e-6")
    assert abs(short_pnl - (-Decimal("23.43849520304805"))) < Decimal("1e-6")
    assert abs(f_exit - Decimal("0.51724164795060876")) < Decimal("1e-6")
    assert abs((f_paid + f_exit) - Decimal("1.006742")) < Decimal("0.001")
    assert abs(net - Decimal("2.554627855150986")) < Decimal("0.01")


def test_user_screenshot_reference():
    _ref_screenshot_case()


def test_both_exits_at_combined_be_net_near_zero():
    q_l = Decimal("10000")
    q_s = Decimal("5000")
    p_l = Decimal("0.06")
    p_s = Decimal("0.058")
    r_gross = Decimal("0")
    f_paid = Decimal("0.4895")
    funding = Decimal("0")
    p_be, _err = combined_be_price(
        q_l=q_l,
        q_s=q_s,
        p_l=p_l,
        p_s=p_s,
        r_gross=r_gross,
        f_paid=f_paid,
        funding_net=funding,
    )
    assert p_be is not None
    net_be = net_pnl_at_price(
        p_be,
        q_l=q_l,
        q_s=q_s,
        p_l=p_l,
        p_s=p_s,
        r_gross=r_gross,
        f_paid=f_paid,
        funding_net=funding,
    )
    assert abs(net_be) < Decimal("1e-4")
    _l, _s, _f, net_split = expected_net_pnl_at_exits(
        q_l=q_l,
        q_s=q_s,
        p_l=p_l,
        p_s=p_s,
        long_exit=p_be,
        short_exit=p_be,
        r_gross=r_gross,
        f_paid=f_paid,
        funding_net=funding,
    )
    assert abs(net_split) < Decimal("1e-4")


def test_same_price_above_be_positive_net_long_bias():
    q_l = Decimal("10000")
    q_s = Decimal("5000")
    p_l = Decimal("0.06")
    p_s = Decimal("0.058")
    p_be, _ = combined_be_price(
        q_l=q_l,
        q_s=q_s,
        p_l=p_l,
        p_s=p_s,
        r_gross=Decimal("0"),
        f_paid=Decimal("0.4895"),
        funding_net=Decimal("0"),
    )
    px = p_be + Decimal("0.001")
    _, _, _, net = expected_net_pnl_at_exits(
        q_l=q_l,
        q_s=q_s,
        p_l=p_l,
        p_s=p_s,
        long_exit=px,
        short_exit=px,
        r_gross=Decimal("0"),
        f_paid=Decimal("0.4895"),
        funding_net=Decimal("0"),
    )
    assert net > Decimal("0")


def test_same_price_below_be_negative_net():
    q_l = Decimal("10000")
    q_s = Decimal("5000")
    p_l = Decimal("0.06")
    p_s = Decimal("0.058")
    p_be, _ = combined_be_price(
        q_l=q_l,
        q_s=q_s,
        p_l=p_l,
        p_s=p_s,
        r_gross=Decimal("0"),
        f_paid=Decimal("0.4895"),
        funding_net=Decimal("0"),
    )
    px = p_be - Decimal("0.001")
    _, _, _, net = expected_net_pnl_at_exits(
        q_l=q_l,
        q_s=q_s,
        p_l=p_l,
        p_s=p_s,
        long_exit=px,
        short_exit=px,
        r_gross=Decimal("0"),
        f_paid=Decimal("0.4895"),
        funding_net=Decimal("0"),
    )
    assert net < Decimal("0")


def test_short_zero_only_long_leg_fees():
    f = exit_closing_fees(
        q_l=Decimal("10000"),
        q_s=Decimal("0"),
        long_exit=Decimal("0.0622"),
        short_exit=None,
    )
    assert f == Decimal("0.00055") * Decimal("10000") * Decimal("0.0622")


def test_enrich_attaches_expected_block():
    status = {
        "combined_be": {"calculation_status": "ok", "price": "0.06220053"},
        "accounting": {
            "accounting_status": "ok",
            "long_qty": "10000",
            "long_avg": "0.06",
            "short_qty": "5000",
            "short_avg": "0.058",
            "realized_gross_pnl": "0",
            "fees_paid": "0.4895",
            "funding_net": "0",
        },
        "exit_levels": {
            "exit_status": "SIMULATION",
            "long_tp_price": "0.06270008647071497",
            "short_sl_price": "0.06268769904060961",
        },
    }
    out = enrich_status_with_expected_exit_pnl(status)
    exp = out["pnl"]["expected_exit"]
    assert exp["disclaimer"] == "SIMULATION"
    assert float(exp["expected_net_pnl"]) == pytest.approx(2.5546, rel=0.01)


def test_drag_tp_changes_only_long_component():
    q_l = Decimal("10000")
    q_s = Decimal("5000")
    p_l = Decimal("0.06")
    p_s = Decimal("0.058")
    be = Decimal("0.06220053")
    sl = Decimal("0.06220053")
    base = expected_net_pnl_at_exits(
        q_l=q_l,
        q_s=q_s,
        p_l=p_l,
        p_s=p_s,
        long_exit=be,
        short_exit=sl,
        r_gross=Decimal("0"),
        f_paid=Decimal("0.4895"),
        funding_net=Decimal("0"),
    )
    moved = expected_net_pnl_at_exits(
        q_l=q_l,
        q_s=q_s,
        p_l=p_l,
        p_s=p_s,
        long_exit=be * Decimal("1.005"),
        short_exit=sl,
        r_gross=Decimal("0"),
        f_paid=Decimal("0.4895"),
        funding_net=Decimal("0"),
    )
    assert moved[0] > base[0]
    assert moved[1] == base[1]
    assert moved[3] > base[3]


def test_realized_hedge_pnl_included_once():
    q_l = Decimal("10000")
    q_s = Decimal("5000")
    p_l = Decimal("0.06")
    p_s = Decimal("0.058")
    px = Decimal("0.06220053")
    _, _, _, n0 = expected_net_pnl_at_exits(
        q_l=q_l,
        q_s=q_s,
        p_l=p_l,
        p_s=p_s,
        long_exit=px,
        short_exit=px,
        r_gross=Decimal("5"),
        f_paid=Decimal("0.4895"),
        funding_net=Decimal("0"),
    )
    _, _, _, n1 = expected_net_pnl_at_exits(
        q_l=q_l,
        q_s=q_s,
        p_l=p_l,
        p_s=p_s,
        long_exit=px,
        short_exit=px,
        r_gross=Decimal("0"),
        f_paid=Decimal("0.4895"),
        funding_net=Decimal("0"),
    )
    assert n0 - n1 == Decimal("5")