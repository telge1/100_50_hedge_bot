"""§5.25 Step 7 re-hedge worker fill parity (target qty + preserved authoritative evidence)."""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

import pytest

from research_charts.hlm_live_rehedge_coordination_v1 import plan_close_rest_cancel_for_rehedge_fill
from research_charts.hlm_hedge_lifecycle_v1 import merge_lifecycle
from research_charts.hlm_order_exchange_lifecycle_integration_v1 import (
    apply_worker_applied_fill_exchange_lifecycle,
)
from research_charts.hlm_setup_actions_v1 import RE_HEDGE_50

SYM = "DOGEUSDT"
LIVE = "hlm-dogeusdt-baee881d-live"
TG = 60


@dataclass
class _Fill:
    execution_id: str
    order_id: str
    action: str
    qty: str
    order_link_id: str = "rh-link"


def _session(*, primary_side: str = "long") -> dict:
    return {
        "symbol": SYM,
        "live_setup_id": LIVE,
        "trade_generation": TG,
        "primary_side": primary_side,
        "order_map": {
            "rh1": {
                "order_id": "rh-oid",
                "hedge_action": "re_hedge_50",
                "rehedge_qty": "100",
                "trade_generation": TG,
            },
        },
        "hedge_lifecycle_p1hfg": {
            "hedge_cum_filled_qty": "200",
            "first_tp_done": True,
            "rehedge_state": "REHEDGE_ACTIVE",
            "rehedge_order_id": "rh-oid",
            "rehedge_submitted_qty": "100",
            "rehedge_trade_generation": TG,
        },
    }


def _apply(sess: dict, *fills: _Fill) -> list[dict]:
    pairs = [(f.execution_id, f.order_id) for f in fills]
    return apply_worker_applied_fill_exchange_lifecycle(
        sess,
        fills=list(fills),
        applied_execution_ids=[],
        applied_fill_orders=pairs,
    )


def _elc(sess: dict) -> dict:
    return (sess.get("exchange_lifecycle_confirmations") or {}).get("re_hedge_50") or {}


def _cancel_plan(sess: dict, *, short_qty: str = "200") -> int:
    lc = merge_lifecycle(sess)
    plan = plan_close_rest_cancel_for_rehedge_fill(
        session_doc=sess,
        lifecycle=lc,
        long_qty=Decimal("400"),
        short_qty=Decimal(short_qty),
    )
    return int(plan.get("pending_count") or 0)


@pytest.mark.parametrize("primary_side", ["long", "short"])
def test_rehedge_partial_40_100_no_full_confirm_or_close_rest_cancel(primary_side: str):
    sess = _session(primary_side=primary_side)
    out = _apply(sess, _Fill("e1", "rh-oid", RE_HEDGE_50, "40"))
    assert out[0]["order_status"] == "PartiallyFilled"
    assert _elc(sess).get("exchange_fill_confirmed") is not True
    assert sess["hedge_lifecycle_p1hfg"]["rehedge_state"] == "REHEDGE_ACTIVE"
    assert _cancel_plan(sess) == 0


@pytest.mark.parametrize("primary_side", ["long", "short"])
def test_rehedge_single_fill_100_full_confirm_and_close_rest_cancel(primary_side: str):
    sess = _session(primary_side=primary_side)
    sess["order_map"]["close_rest_auto_v1"] = {
        "order_id": "cr-oid",
        "hedge_action": "hedge_close_rest",
    }
    sess["hedge_lifecycle_p1hfg"]["close_rest_state"] = "CLOSE_REST_ACTIVE"
    out = _apply(sess, _Fill("e1", "rh-oid", RE_HEDGE_50, "100"))
    assert out[0]["order_status"] == "Filled"
    assert _elc(sess).get("exchange_fill_confirmed") is True
    assert sess["hedge_lifecycle_p1hfg"]["rehedge_state"] == "REHEDGE_FILLED"
    assert _cancel_plan(sess) == 1


@pytest.mark.parametrize("primary_side", ["long", "short"])
def test_rehedge_wrong_order_identity_stays_partial(primary_side: str):
    sess = _session(primary_side=primary_side)
    sess["hedge_lifecycle_p1hfg"]["rehedge_order_id"] = "other-oid"
    out = _apply(sess, _Fill("e1", "rh-oid", RE_HEDGE_50, "100"))
    assert out[0]["order_status"] == "PartiallyFilled"
    assert _elc(sess).get("exchange_fill_confirmed") is not True


def test_rehedge_stale_generation_target_ignored():
    sess = _session()
    sess["order_map"]["rh1"]["trade_generation"] = TG - 1
    sess["hedge_lifecycle_p1hfg"].pop("rehedge_submitted_qty", None)
    out = _apply(sess, _Fill("e1", "rh-oid", RE_HEDGE_50, "100"))
    assert out[0]["order_status"] == "PartiallyFilled"


def test_rehedge_double_apply_is_idempotent():
    sess = _session()
    fills = [_Fill("e1", "rh-oid", RE_HEDGE_50, "100")]
    first = apply_worker_applied_fill_exchange_lifecycle(
        sess,
        fills=fills,
        applied_execution_ids=[],
        applied_fill_orders=[("e1", "rh-oid")],
    )
    second = apply_worker_applied_fill_exchange_lifecycle(
        sess,
        fills=fills,
        applied_execution_ids=[],
        applied_fill_orders=[("e1", "rh-oid")],
    )
    assert first[0]["order_status"] == "Filled"
    assert _elc(sess).get("accounting_complete") is True
    if second:
        assert second[0].get("order_status") == "Filled"
    assert _elc(sess).get("accounting_complete") is True
    assert not (sess.get("execution_accounting_pending") or {}).get("re_hedge_50")