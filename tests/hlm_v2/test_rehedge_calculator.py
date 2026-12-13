"""Re-Hedge (F4) calculator — isolation and legacy equivalence."""

from __future__ import annotations

import ast
import copy
from decimal import Decimal
from pathlib import Path

from hlm.strategy.partial_tp import partial_close_25_qty
from hlm.strategy.rehedge import (
    InitialRehedgeQtyInput,
    RehedgeTargetInput,
    RequiredRehedgeQtyInput,
    compute_initial_rehedge_qty,
    compute_re_hedge_target_qty,
    compute_required_rehedge_qty,
    re_hedge_target_qty,
)

_REPO = Path(__file__).resolve().parents[2]
_PKG = _REPO / "src" / "hlm" / "strategy" / "rehedge"


def test_f4_verified_q0_10000_short_2500_opens_2500():
    q0 = Decimal("10000")
    short = Decimal("2500")
    assert re_hedge_target_qty(q0, short) == Decimal("2500")
    assert re_hedge_target_qty(q0, Decimal("5000")) == Decimal("0")


def test_modular_matches_legacy_re_hedge_target_qty():
    from research_charts.hlm_hedge_targets_v1 import re_hedge_target_qty as leg

    cases = [
        (Decimal("5000"), Decimal("2500"), None),
        (Decimal("8000"), Decimal("4000"), Decimal("1")),
        (Decimal("400"), Decimal("200"), Decimal("1")),
        (Decimal("100"), Decimal("150"), Decimal("1")),
    ]
    for q0, short, step in cases:
        assert re_hedge_target_qty(q0, short, step=step) == leg(q0, short, step=step)


def test_dynamic_initial_rehedge_long400_short200_tp100():
    plan = compute_initial_rehedge_qty(
        InitialRehedgeQtyInput(
            long_qty=Decimal("400"),
            short_qty=Decimal("200"),
            pending_partial_tp=Decimal("100"),
            qty_step=Decimal("1"),
        )
    )
    assert plan["ok"] is True
    assert plan["qty"] == Decimal("100")


def test_legacy_live_initial_rehedge_matches_modular():
    from research_charts.hlm_hedge_lifecycle_v1 import TP_ACTIVE
    from research_charts.hlm_live_rehedge_qty_v1 import initial_rehedge_qty as leg_initial

    lc = {"tp_state": TP_ACTIVE, "tp_ack": True, "tp_submitted_qty": "100"}
    doc = {"order_map": {"tp1": {"hedge_action": "hedge_close_25", "partial_tp_qty": "100"}}}
    leg = leg_initial(
        symbol="DOGEUSDT",
        long_qty=Decimal("400"),
        short_qty=Decimal("200"),
        lifecycle=lc,
        session_doc=doc,
    )
    mod = compute_initial_rehedge_qty(
        InitialRehedgeQtyInput(
            long_qty=Decimal("400"),
            short_qty=Decimal("200"),
            pending_partial_tp=Decimal("100"),
            qty_step=Decimal("1"),
        )
    )
    assert leg == mod


def test_legacy_required_rehedge_after_close_rest():
    from research_charts.hlm_live_rehedge_qty_v1 import required_rehedge_qty as leg_required

    leg = leg_required(
        symbol="DOGEUSDT",
        long_qty=Decimal("400"),
        short_qty=Decimal("0"),
        order_map={"rh1": {"hedge_action": "re_hedge_50", "order_id": "rh-oid", "rehedge_qty": "100"}},
        open_orders=[{"orderId": "rh-oid", "side": "Sell", "qty": "100", "reduceOnly": False, "orderStatus": "New"}],
        exclude_rehedge_order_id="rh-oid",
    )
    mod = compute_required_rehedge_qty(
        RequiredRehedgeQtyInput(
            long_qty=Decimal("400"),
            short_qty=Decimal("0"),
            pending_other_open=Decimal("0"),
            qty_step=Decimal("1"),
        )
    )
    assert leg["ok"] and mod["ok"]
    assert leg["qty"] == mod["qty"] == Decimal("200")


def test_missing_long_rejected_no_fallback_qty():
    out = compute_initial_rehedge_qty(
        InitialRehedgeQtyInput(
            long_qty=Decimal("0"),
            short_qty=Decimal("100"),
            pending_partial_tp=Decimal("0"),
        )
    )
    assert out["ok"] is False and out["error"] == "no_confirmed_long"
    assert out["qty"] == Decimal("0")


def test_target_satisfied_when_hedge_at_50pct():
    out = compute_initial_rehedge_qty(
        InitialRehedgeQtyInput(
            long_qty=Decimal("400"),
            short_qty=Decimal("200"),
            pending_partial_tp=Decimal("0"),
            qty_step=Decimal("1"),
        )
    )
    assert out["ok"] is False and out["error"] == "rehedge_target_satisfied"


def test_input_immutability():
    inp = RehedgeTargetInput(original_long_qty=Decimal("5000"), current_short_qty=Decimal("2000"))
    before = copy.deepcopy(inp)
    compute_re_hedge_target_qty(inp)
    assert inp == before


def test_rehedge_package_has_no_prohibited_imports():
    forbidden_prefixes = (
        "research_charts",
        "dashboard",
        "requests",
        "httpx",
        "websocket",
        "aiohttp",
        "hlm.observability",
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


def test_f4_distinct_from_f2_on_same_q0():
    q0 = Decimal("500")
    assert partial_close_25_qty(q0) == Decimal("125")
    assert re_hedge_target_qty(q0, Decimal("0")) == Decimal("250")