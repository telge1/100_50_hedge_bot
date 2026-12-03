"""HLM Central Order Engine P1 — initial hedge + cancel/replace prepare."""

from __future__ import annotations

from decimal import Decimal

import pytest

from research_charts.hlm_central_order_engine_v1 import build_short_stop_market_conditional
from research_charts.hlm_exit_cancel_replace_v1 import CancelReplaceContext, run_cancel_replace_prepare
from research_charts.hlm_live_conditional_prepare_v1 import prepare_sell_stop_market_conditional
from research_charts.hlm_live_exchange_snapshot_v1 import fixture_snapshot
from research_charts.hlm_live_gate_v1 import assert_live_execution_locked
from research_charts.hlm_live_hedge_line_drag_sync_v1 import prepare_hedge_line_cancel_replace
from research_charts.hlm_live_preview_drag_v1 import preview_drag_update_price
from research_charts.hlm_live_trigger_guard_v1 import trigger_already_crossed


def test_initial_hedge_payload_matches_order_engine():
    body = build_short_stop_market_conditional(
        symbol="DOGEUSDT",
        qty=Decimal("50"),
        trigger_price=Decimal("0.05161"),
        trigger_direction=2,
        order_link_id="l:test",
    )
    assert body["side"] == "Sell"
    assert body["orderType"] == "Market"
    assert body["positionIdx"] == 2
    assert body["triggerDirection"] == 2
    assert body["triggerBy"] == "LastPrice"
    assert body["timeInForce"] == "IOC"
    assert body.get("reduceOnly") in (False, None)
    assert body.get("closeOnTrigger") is False
    assert "tpLimitPrice" not in body


def test_prepare_sell_stop_uses_central_engine(monkeypatch):
    monkeypatch.setenv("HLM_LIVE_PREVIEW_ENABLED", "1")
    assert_live_execution_locked()
    prep = prepare_sell_stop_market_conditional(
        symbol="DOGEUSDT",
        live_setup_id="hlm-dogeusdt-abc-live",
        live_line_ref="line-1",
        revision=1,
        hedge_action="hedge_open_50",
        trigger_price=Decimal("0.09"),
        trigger_direction="down",
        qty=Decimal("100"),
    )
    assert prep["ok"] is True
    assert prep["central_order_engine"]["verified_lab_action"] == "C_short_stop_market"
    assert prep["body"]["timeInForce"] == "IOC"


def test_trigger_crossed_blocks_down_hedge():
    assert trigger_already_crossed(
        trigger_price=Decimal("0.09"),
        trigger_direction="down",
        mark_price=Decimal("0.088"),
        last_price=Decimal("0.087"),
    )


def test_drag_end_prepares_cancel_replace_no_writes(monkeypatch, tmp_path):
    monkeypatch.setenv("HLM_LIVE_PREVIEW_ENABLED", "1")
    preview = {
        "symbol": "DOGEUSDT",
        "live_setup_id": "hlm-dogeusdt-x-live",
        "revision": 1,
        "strategy": {"planned_long_qty": "400"},
        "action_lines": [
            {
                "live_line_ref": "L1",
                "sim_drawing_id": "d1",
                "hedge_action": "hedge_open_50",
                "trigger_direction": "down",
                "trigger_price_exchange": "0.10",
            }
        ],
    }
    body = {
        "symbol": "DOGEUSDT",
        "sim_drawing_id": "d1",
        "trigger_price": "0.095",
        "exchange_snapshot": {
            "long_qty": "400",
            "short_qty": "0",
            "last_price": "0.12",
        },
    }

    class _Sess:
        drawings = None

        def _assert(self):
            pass

    monkeypatch.setattr(
        "research_charts.hlm_live_preview_drag_v1.assert_sim_source_drawing",
        lambda *a, **k: None,
    )
    monkeypatch.setattr("research_charts.hlm_live_preview_drag_v1.save_preview", lambda *a, **k: None)

    out = preview_drag_update_price(_Sess(), preview, body, preview_root=tmp_path)
    assert out["ok"] is True
    assert out["exchange_writes"] == 0
    assert out["cancel_replace_plan"]["pipeline"] == "conditional_cancel_replace"


def test_cancel_replace_blocks_foreign_order():
    ctx = CancelReplaceContext(
        leg="long_tp",
        symbol="DOGEUSDT",
        setup_id="hlm-doge",
        target_price=Decimal("0.07"),
        long_qty=Decimal("400"),
        short_qty=Decimal("0"),
        existing_order_id="oid",
        order_link_id="foreign-link",
        order_status="New",
        ws_confirmed=True,
    )
    plan = run_cancel_replace_prepare(ctx)
    assert plan["status"] == "BLOCKED"
    assert "foreign" in str(plan.get("context", {}).get("blocked_reason", ""))


def test_hedge_line_cr_plan_shape(monkeypatch):
    monkeypatch.setattr(
        "research_charts.hlm_live_conditional_prepare_v1.fetch_live_price_snapshot",
        lambda *a, **k: __import__(
            "research_charts.hlm_live_price_snapshot_v1", fromlist=["LivePriceSnapshot"]
        ).LivePriceSnapshot("DOGEUSDT", Decimal("0.12"), None, "t", __import__("time").time()),
    )
    snap = fixture_snapshot(symbol="DOGEUSDT", planned_q0=Decimal("400"), variant="B")
    snap.last_price = Decimal("0.12")
    preview = {
        "symbol": "DOGEUSDT",
        "live_setup_id": "hlm-doge-live",
        "strategy": {"planned_long_qty": "400"},
    }
    line = {
        "live_line_ref": "L1",
        "hedge_action": "hedge_open_50",
        "trigger_direction": "down",
        "trigger_price_exchange": "0.10",
    }
    plan = prepare_hedge_line_cancel_replace(
        preview=preview,
        line=line,
        old_trigger=Decimal("0.10"),
        new_trigger=Decimal("0.095"),
        snap=snap,
        existing_order={"orderId": "123", "orderLinkId": "l:hlm-doge:L1:hedge_open_50:1"},
    )
    assert plan["prepare_only"] is True
    assert plan["exchange_writes"] == 0
    assert plan["replacement"]["body"]["triggerDirection"] == 2