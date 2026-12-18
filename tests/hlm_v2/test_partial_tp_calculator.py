"""Partial TP (F2) calculator — isolation and legacy equivalence."""

from __future__ import annotations

import ast
import copy
from decimal import Decimal
from pathlib import Path

from hlm.strategy.hedge import initial_hedge_qty
from hlm.strategy.partial_tp import (
    DEFAULT_PARTIAL_TP_Q0_FRACTION,
    PartialTpQuantityInput,
    compute_partial_tp_qty,
    partial_close_25_qty,
)

_REPO = Path(__file__).resolve().parents[2]
_PKG = _REPO / "src" / "hlm" / "strategy" / "partial_tp"


def test_f2_verified_500_q0_125_partial_tp_with_250_hedge_context():
    """F2: 25pp of Q0=500 → 125; F1 hedge on same Q0 is 250 (separate formula)."""
    q0 = Decimal("500")
    assert initial_hedge_qty(q0) == Decimal("250")
    assert partial_close_25_qty(q0) == Decimal("125")
    assert compute_partial_tp_qty(PartialTpQuantityInput(confirmed_original_qty=q0)) == Decimal("125")


def test_modular_matches_legacy_partial_close_25():
    from research_charts.hlm_hedge_targets_v1 import partial_close_25_qty as leg

    cases = [
        (Decimal("400"), None),
        (Decimal("8000"), Decimal("1")),
        (Decimal("100"), Decimal("1")),
        (Decimal("33"), Decimal("10")),
    ]
    for q0, step in cases:
        assert partial_close_25_qty(q0, step=step) == leg(q0, step=step)


def test_fraction_is_25_percentage_points_of_q0():
    assert DEFAULT_PARTIAL_TP_Q0_FRACTION == Decimal("0.25")


def test_input_immutability():
    inp = PartialTpQuantityInput(confirmed_original_qty=Decimal("500"), qty_step=Decimal("1"))
    before = copy.deepcopy(inp)
    compute_partial_tp_qty(inp)
    assert inp == before


def test_partial_tp_package_has_no_prohibited_imports():
    forbidden_prefixes = (
        "research_charts",
        "dashboard",
        "requests",
        "httpx",
        "websocket",
        "aiohttp",
    )
    for path in _PKG.glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    root = alias.name.split(".")[0]
                    assert root not in forbidden_prefixes, alias.name
            elif isinstance(node, ast.ImportFrom) and node.module:
                root = node.module.split(".")[0]
                assert root not in forbidden_prefixes, node.module