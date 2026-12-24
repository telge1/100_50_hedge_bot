"""Binding conservative taker fee policy — LONG/SHORT symmetry + Dynamic BE."""

from __future__ import annotations

from decimal import Decimal

import pytest

from hlm.accounting import replay_ledger, resolve_fill_fee
from hlm.accounting.fee_policy import is_accounted_fill_action
from hlm.core.fee_policy import (
    CONSERVATIVE_TAKER_FEE_RATE,
    estimated_future_close_fees_at_price,
    fee_on_executed_notional,
)
from hlm.strategy.break_even import DEFAULT_FEE_CLOSE, compute_combined_break_even, net_pnl_at_price
from hlm.accounting import (
    AccountingFill,
    HEDGE_FINAL_CLOSE,
    HEDGE_OPEN_50,
    MAIN_LONG_CLOSE,
    MAIN_LONG_OPEN,
    MAIN_SHORT_CLOSE,
    MAIN_SHORT_OPEN,
)
from hlm.strategy.break_even import break_even_input_from_accounting

from research_charts.hlm_combined_be_v1 import net_pnl_at_price as legacy_net_pnl
from research_charts.hlm_simulation_accounting_v1 import cycle_b_state_after_step


def test_single_central_fee_rate_matches_break_even_default() -> None:
    assert CONSERVATIVE_TAKER_FEE_RATE == Decimal("0.00055")
    assert DEFAULT_FEE_CLOSE == CONSERVATIVE_TAKER_FEE_RATE


@pytest.mark.parametrize(
    "side,idx,action",
    [
        ("Buy", 1, MAIN_LONG_OPEN),
        ("Sell", 2, MAIN_SHORT_OPEN),
        ("Sell", 2, HEDGE_OPEN_50),
        ("Buy", 1, HEDGE_OPEN_50),
        ("Sell", 1, MAIN_LONG_CLOSE),
        ("Buy", 2, MAIN_SHORT_CLOSE),
        ("Buy", 2, HEDGE_FINAL_CLOSE),
        ("Sell", 1, HEDGE_FINAL_CLOSE),
    ],
)
def test_mirrored_execution_fee_on_notional(side: str, idx: int, action: str) -> None:
    qty = Decimal("5000")
    px = Decimal("0.058")
    expected = (qty * px * CONSERVATIVE_TAKER_FEE_RATE).quantize(Decimal("0.00000001"))
    assert fee_on_executed_notional(qty=qty, execution_price=px) == expected
    fill = AccountingFill(
        hedge_setup_id="s",
        symbol="DOGEUSDT",
        execution_id=f"x-{idx}",
        order_id="o",
        order_link_id=None,
        timestamp="t",
        side=side,
        position_idx=idx,
        action=action,
        qty=qty,
        fill_price=px,
        fee=Decimal("9.99"),
        fee_currency="USDT",
        data_source="TEST",
    )
    assert is_accounted_fill_action(action)
    assert resolve_fill_fee(fill) == expected
    assert fill.exchange_reported_fee == Decimal("9.99")


def test_future_close_fees_not_added_to_fees_paid() -> None:
    st = cycle_b_state_after_step(3)
    mark = Decimal("0.057")
    f_future = estimated_future_close_fees_at_price(
        long_qty=st.long_qty,
        short_qty=st.short_qty,
        price=mark,
    )
    mod = net_pnl_at_price(
        mark,
        q_l=st.long_qty,
        q_s=st.short_qty,
        p_l=st.long_avg,
        p_s=st.short_avg,
        r_gross=st.realized_gross_pnl,
        f_paid=st.fees_paid,
        funding_net=st.funding_net,
    )
    leg = legacy_net_pnl(
        mark,
        q_l=st.long_qty,
        q_s=st.short_qty,
        p_l=st.long_avg,
        p_s=st.short_avg,
        r_gross=st.realized_gross_pnl,
        f_paid=st.fees_paid,
        funding_net=st.funding_net,
    )
    assert mod == leg
    assert f_future == DEFAULT_FEE_CLOSE * (st.long_qty + st.short_qty) * mark


def test_dynamic_be_uses_same_fee_rate_after_ledger_replay() -> None:
    from research_charts.hlm_combined_be_v1 import compute_combined_be
    from research_charts.hlm_position_model_v1 import HlmPositionSnapshot, utc_now_iso
    from research_charts.hlm_setup_ledger_v1 import replay_ledger as legacy_replay
    from research_charts.hlm_simulation_accounting_v1 import fixture_doge_cycle_b

    fills = fixture_doge_cycle_b()
    legacy_st = legacy_replay(fills, hedge_setup_id="hlm-sim-doge-cycle", symbol="DOGEUSDT")
    snap = HlmPositionSnapshot(
        hedge_setup_id="hlm-sim-doge-cycle",
        symbol="DOGEUSDT",
        data_source="SIMULATION",
        bias="long",
        snapshot_timestamp=utc_now_iso(),
        long_position=None,
        short_position=None,
        mark_price=Decimal("0.057"),
        original_main_position_qty=Decimal("10000"),
        snapshot_status="active",
    )
    at = utc_now_iso()
    legacy_be = compute_combined_be(legacy_st, snap, calculated_at=at)
    modular_st = replay_ledger(
        [
            AccountingFill(
                hedge_setup_id=f.hedge_setup_id,
                symbol=f.symbol,
                execution_id=f.execution_id,
                order_id=f.order_id,
                order_link_id=f.order_link_id,
                timestamp=f.timestamp,
                side=f.side,
                position_idx=f.position_idx,
                action=f.action,
                qty=f.qty,
                fill_price=f.fill_price,
                fee=f.fee,
                fee_currency=f.fee_currency,
                data_source=f.data_source,
                funding_delta=f.funding_delta,
            )
            for f in fills
        ],
        hedge_setup_id="hlm-sim-doge-cycle",
        symbol="DOGEUSDT",
    )
    modular_be = compute_combined_break_even(
        break_even_input_from_accounting(modular_st),
        mark_price=snap.mark_price,
        calculated_at=at,
    )
    assert legacy_be.to_dict() == modular_be.to_dict()