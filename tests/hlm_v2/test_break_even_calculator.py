"""Dynamic break-even calculator — isolation and legacy equivalence."""

from __future__ import annotations

import ast
import copy
from decimal import Decimal
from pathlib import Path

import pytest

from hlm.strategy.break_even import (
    DEFAULT_FEE_CLOSE,
    BreakEvenAccountingInput,
    combined_be_price,
    compute_combined_break_even,
    net_pnl_at_price,
)

_REPO = Path(__file__).resolve().parents[2]
_BE_PKG = _REPO / "src" / "hlm" / "strategy" / "break_even"
_FC = DEFAULT_FEE_CLOSE


def _ok_input(**overrides: object) -> BreakEvenAccountingInput:
    base = dict(
        accounting_status="ok",
        long_qty=Decimal("10000"),
        long_avg=Decimal("0.060000"),
        short_qty=Decimal("5000"),
        short_avg=Decimal("0.058000"),
        realized_gross_pnl=Decimal("0"),
        fees_paid=Decimal("600") * _FC + Decimal("290") * _FC,
        funding_net=Decimal("0"),
        ledger_revision="rev-a",
    )
    base.update(overrides)
    return BreakEvenAccountingInput(**base)  # type: ignore[arg-type]


def test_modular_matches_legacy_scenario_a_decimal():
    from research_charts.hlm_combined_be_v1 import combined_be_price as leg_price
    from research_charts.hlm_combined_be_v1 import net_pnl_at_price as leg_net

    inp = _ok_input()
    ql, qs, pl, ps = inp.long_qty, inp.short_qty, inp.long_avg, inp.short_avg
    mod_be, mod_err = combined_be_price(
        q_l=ql,
        q_s=qs,
        p_l=pl,
        p_s=ps,
        r_gross=inp.realized_gross_pnl,
        f_paid=inp.fees_paid,
        funding_net=inp.funding_net,
    )
    leg_be, leg_err = leg_price(
        q_l=ql,
        q_s=qs,
        p_l=pl,
        p_s=ps,
        r_gross=inp.realized_gross_pnl,
        f_paid=inp.fees_paid,
        funding_net=inp.funding_net,
    )
    assert mod_err == leg_err
    assert mod_be == leg_be
    assert mod_be is not None
    assert leg_net(mod_be, q_l=ql, q_s=qs, p_l=pl, p_s=ps, r_gross=inp.realized_gross_pnl, f_paid=inp.fees_paid, funding_net=inp.funding_net) == net_pnl_at_price(
        mod_be,
        q_l=ql,
        q_s=qs,
        p_l=pl,
        p_s=ps,
        r_gross=inp.realized_gross_pnl,
        f_paid=inp.fees_paid,
        funding_net=inp.funding_net,
    )


def test_compute_matches_legacy_cycle_b_step6():
    from research_charts.hlm_combined_be_v1 import compute_combined_be
    from research_charts.hlm_position_model_v1 import HlmPositionSnapshot, utc_now_iso
    from research_charts.hlm_simulation_accounting_v1 import cycle_b_state_after_step

    st = cycle_b_state_after_step(6)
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
    at = utc_now_iso()
    legacy = compute_combined_be(st, snap, calculated_at=at)
    modular = compute_combined_break_even(
        BreakEvenAccountingInput(
            accounting_status=st.accounting_status,
            long_qty=st.long_qty,
            long_avg=st.long_avg,
            short_qty=st.short_qty,
            short_avg=st.short_avg,
            realized_gross_pnl=st.realized_gross_pnl,
            fees_paid=st.fees_paid,
            funding_net=st.funding_net,
            ledger_revision=st.ledger_revision,
        ),
        mark_price=snap.mark_price,
        calculated_at=at,
    )
    assert legacy.to_dict() == modular.to_dict()


def test_input_immutability():
    inp = _ok_input()
    before = copy.deepcopy(inp)
    compute_combined_break_even(inp, mark_price=Decimal("0.06"), calculated_at="t")
    assert inp == before


def test_mark_price_affects_net_pnl_only():
    inp = _ok_input()
    be1 = compute_combined_break_even(inp, mark_price=Decimal("0.055"), calculated_at="t1")
    be2 = compute_combined_break_even(inp, mark_price=Decimal("0.065"), calculated_at="t2")
    assert be1.price == be2.price
    assert be1.calculation_revision == be2.calculation_revision
    assert be1.net_pnl_at_mark != be2.net_pnl_at_mark


def test_accounting_unavailable():
    inp = _ok_input(accounting_status="ledger_missing")
    out = compute_combined_break_even(inp, mark_price=None, calculated_at="t")
    assert out.calculation_status == "unavailable"
    assert out.reason == "accounting_unavailable"


def test_edge_cases_match_combined_be_price():
    from research_charts.hlm_combined_be_v1 import combined_be_price as leg_price

    cases = [
        dict(q_l=Decimal("0"), q_s=Decimal("0"), p_l=None, p_s=None),
        dict(q_l=Decimal("1"), q_s=Decimal("0"), p_l=None, p_s=None),
        dict(
            q_l=Decimal("1"),
            q_s=Decimal("1"),
            p_l=Decimal("1"),
            p_s=Decimal("1"),
            r_gross=Decimal("0"),
            f_paid=Decimal("0"),
            funding_net=Decimal("0"),
        ),
    ]
    for kw in cases:
        defaults = dict(
            q_l=Decimal("1000"),
            q_s=Decimal("0"),
            p_l=Decimal("0.1"),
            p_s=None,
            r_gross=Decimal("0"),
            f_paid=Decimal("0.055"),
            funding_net=Decimal("0"),
        )
        defaults.update(kw)
        assert combined_be_price(**defaults) == leg_price(**defaults)


def test_break_even_package_has_no_prohibited_imports():
    forbidden_prefixes = (
        "research_charts",
        "dashboard",
        "requests",
        "httpx",
        "websocket",
        "aiohttp",
    )
    for path in _BE_PKG.glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    root = alias.name.split(".")[0]
                    assert root not in forbidden_prefixes, alias.name
            elif isinstance(node, ast.ImportFrom) and node.module:
                root = node.module.split(".")[0]
                assert root not in forbidden_prefixes, node.module