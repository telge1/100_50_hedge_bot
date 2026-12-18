"""Hedge Open calculator — isolation and legacy equivalence."""

from __future__ import annotations

import ast
import copy
from decimal import Decimal
from pathlib import Path

import pytest

from hlm.strategy.hedge import (
    DEFAULT_HEDGE_OPEN_FRACTION,
    EmergencyHedgeGapInput,
    EmergencyHedgeQtyInput,
    HedgeOpenQuantityInput,
    compute_emergency_hedge_gap_qty,
    compute_emergency_hedge_qty,
    compute_hedge_open_qty,
    emergency_hedge_gap_qty,
    emergency_hedge_qty,
    initial_hedge_qty,
    round_qty,
)

_REPO = Path(__file__).resolve().parents[2]
_HEDGE_PKG = _REPO / "src" / "hlm" / "strategy" / "hedge"


def test_f1_500_long_yields_250_hedge_open():
    assert initial_hedge_qty(Decimal("500")) == Decimal("250")
    inp = HedgeOpenQuantityInput(confirmed_original_qty=Decimal("500"))
    assert compute_hedge_open_qty(inp) == Decimal("250")


def test_modular_matches_legacy_initial_hedge_and_round_qty():
    from research_charts.hlm_hedge_targets_v1 import initial_hedge_qty as leg_initial
    from research_charts.hlm_hedge_targets_v1 import round_qty as leg_round

    cases = [
        (Decimal("500"), None),
        (Decimal("100"), Decimal("1")),
        (Decimal("10000"), Decimal("1")),
        (Decimal("33"), Decimal("10")),
    ]
    for q0, step in cases:
        assert initial_hedge_qty(q0, step=step) == leg_initial(q0, step=step)
        assert round_qty(q0, step=step) == leg_round(q0, step=step)


def test_hedge_open_fraction_is_verified_50_percent():
    assert DEFAULT_HEDGE_OPEN_FRACTION == Decimal("0.5")


def test_input_immutability():
    inp = HedgeOpenQuantityInput(confirmed_original_qty=Decimal("500"), qty_step=Decimal("1"))
    before = copy.deepcopy(inp)
    compute_hedge_open_qty(inp)
    assert inp == before


def test_round_qty_non_positive_returns_zero_with_step():
    assert round_qty(Decimal("0"), step=Decimal("1")) == Decimal("0")
    assert round_qty(Decimal("-5"), step=Decimal("1")) == Decimal("0")


def test_round_qty_step_down():
    assert round_qty(Decimal("49.9"), step=Decimal("10")) == Decimal("40")


@pytest.mark.parametrize(
    "case",
    __import__("json")
    .loads((__import__("pathlib").Path(__file__).parent / "fixtures" / "emergency_hedge_g1_baseline_599d08ef.json").read_text())[
        "cases"
    ],
)
def test_g1_matches_independent_599d08ef_reference(case: dict):
    step = Decimal(case["step"]) if case.get("step") else None
    qty = emergency_hedge_qty(Decimal(case["long"]), Decimal(case["short"]), step=step)
    assert format(qty, "f") == case["expected"]


def test_modular_g1_matches_legacy_bridge():
    from research_charts.hlm_hedge_targets_v1 import emergency_hedge_qty as leg

    for long, short, step in [
        (Decimal("100"), Decimal("40"), None),
        (Decimal("100"), Decimal("100"), None),
        (Decimal("50"), Decimal("10"), Decimal("1")),
    ]:
        assert emergency_hedge_qty(long, short, step=step) == leg(long, short, step=step)


def test_g1_input_immutability():
    inp = EmergencyHedgeQtyInput(current_long_qty=Decimal("100"), current_short_qty=Decimal("40"))
    before = copy.deepcopy(inp)
    compute_emergency_hedge_qty(inp)
    assert inp == before


def test_g1_gap_short_primary_mirrors_long_primary():
    q0, hedge = Decimal("500"), Decimal("250")
    assert emergency_hedge_gap_qty(q0, hedge, step=Decimal("1")) == Decimal("250")
    bridge = emergency_hedge_qty(q0, hedge, step=Decimal("1"))
    assert bridge == emergency_hedge_gap_qty(q0, hedge, step=Decimal("1"))


def test_g1_gap_input_wrapper():
    inp = EmergencyHedgeGapInput(primary_qty=Decimal("100"), hedge_qty=Decimal("40"))
    assert compute_emergency_hedge_gap_qty(inp) == Decimal("60")


def test_hedge_package_has_no_prohibited_imports():
    forbidden_prefixes = (
        "research_charts",
        "dashboard",
        "requests",
        "httpx",
        "websocket",
        "aiohttp",
    )
    for path in _HEDGE_PKG.glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    root = alias.name.split(".")[0]
                    assert root not in forbidden_prefixes, alias.name
            elif isinstance(node, ast.ImportFrom) and node.module:
                root = node.module.split(".")[0]
                assert root not in forbidden_prefixes, node.module