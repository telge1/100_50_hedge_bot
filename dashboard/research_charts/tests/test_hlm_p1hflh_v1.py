"""P1HFL-H — hedge stop market aligned to Long Limit baseline (adapter + binding + flat)."""

from __future__ import annotations

import sys
from decimal import Decimal
from pathlib import Path

import pytest

DASHBOARD_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(DASHBOARD_ROOT))

from research_charts.hlm_live_flat_position_reconcile_v1 import (  # noqa: E402
    FLAT_OUTCOME,
    _apply_flat_session_release,
    assess_flat_release_eligibility,
)
from research_charts.hlm_live_hedge_conditional_confirm_v1 import (  # noqa: E402
    confirm_hedge_stop_market_create,
)
from research_charts.hlm_live_real_chart_order_adapter_v1 import (  # noqa: E402
    KIND_HEDGE_STOP_MARKET,
    bind_chart_line_to_exchange,
)
from research_charts.hlm_live_real_status_v1 import enrich_hlm_status_from_real_session  # noqa: E402

_DOGE = {
    "symbol": "DOGEUSDT",
    "tick_size": "0.00001",
    "qty_step": "1",
    "min_order_qty": "1",
    "min_notional_value": "5",
    "price_scale": 5,
}


class _OmStop:
    def __init__(self, rows):
        self._rows = rows
        self.reads = 0

    def fetch_open_orders_direct(self, symbol, order_filter="StopOrder"):
        self.reads += 1
        return [{"info": dict(r)} for r in self._rows]

    def fetch_open_orders(self, symbol, category="linear"):
        return self._rows


def test_conditional_confirm_untriggered_is_success():
    row = {
        "orderId": "966494bb-1574-400e-82e8-06694f352b44",
        "orderLinkId": "h:bb600d70:929d07d9",
        "symbol": "DOGEUSDT",
        "side": "Sell",
        "positionIdx": 2,
        "orderStatus": "Untriggered",
        "triggerPrice": "0.05424",
        "triggerBy": "LastPrice",
        "qty": "200",
        "leavesQty": "200",
        "orderType": "Market",
    }
    om = _OmStop([row])
    out = confirm_hedge_stop_market_create(
        om,
        symbol="DOGEUSDT",
        order_id=row["orderId"],
        order_link_id=row["orderLinkId"],
        expected_trigger="0.05424",
        expected_qty="200",
        timeout=0.2,
    )
    assert out.get("ok") is True
    assert out.get("conditional_confirmed") is True
    assert out.get("terminal_confirmed") is False
    assert out.get("normalized_status") == "untriggered"
    assert out.get("order_id") == row["orderId"]


def test_close_rest_buy_stop_confirms_on_open_book():
    row = {
        "orderId": "cr-buy-1",
        "orderLinkId": "h:test:cr",
        "symbol": "DOGEUSDT",
        "side": "Buy",
        "positionIdx": 2,
        "orderStatus": "Untriggered",
        "triggerPrice": "0.05550",
        "triggerBy": "LastPrice",
        "qty": "100",
        "leavesQty": "100",
        "reduceOnly": True,
        "orderType": "Market",
    }
    om = _OmStop([row])
    out = confirm_hedge_stop_market_create(
        om,
        symbol="DOGEUSDT",
        order_id=row["orderId"],
        order_link_id=row["orderLinkId"],
        expected_trigger="0.05550",
        expected_qty="100",
        timeout=0.2,
    )
    assert out.get("conditional_confirmed") is True


def test_bind_chart_line_requires_confirmed_create():
    session: dict = {"order_map": {}, "entry_order_link_generation": 3}
    preview = {
        "symbol": "DOGEUSDT",
        "prepared_orders": [
            {
                "ok": True,
                "prepare_only": True,
                "action": "hedge_open_50",
                "live_line_ref": "ll-test",
                "body": {"triggerPrice": "0.05424", "qty": "200"},
            }
        ],
    }
    line = {
        "live_line_ref": "ll-test",
        "hedge_action": "hedge_open_50",
        "sim_drawing_id": "d-test",
        "trigger_price_exchange": "0.05424",
    }
    prep = preview["prepared_orders"][0]
    ambiguous = bind_chart_line_to_exchange(
        session,
        preview,
        live_line_ref="ll-test",
        line=line,
        prep=prep,
        submit_out={"confirm": {"ok": False, "reason": "timeout"}},
        chart_kind=KIND_HEDGE_STOP_MARKET,
    )
    assert ambiguous.get("bound") is False
    assert session["order_map"] == {}

    confirmed = bind_chart_line_to_exchange(
        session,
        preview,
        live_line_ref="ll-test",
        line=line,
        prep=prep,
        submit_out={
            "confirm": {
                "ok": True,
                "create_confirmed": True,
                "conditional_confirmed": True,
                "order_id": "oid-1",
                "order_link_id": "link-1",
                "trigger_price": "0.05424",
            }
        },
        chart_kind=KIND_HEDGE_STOP_MARKET,
    )
    assert confirmed.get("bound") is True
    assert session["order_map"]["ll-test"]["order_id"] == "oid-1"
    assert preview["prepared_orders"][0]["prepare_only"] is False
    assert preview["prepared_orders"][0]["exchange_submitted"] is True
    assert line["exchange_status"] == "ACTIVE"


def test_ambiguous_conditional_ack_skips_emergency_fallback(monkeypatch):
    """P1HFL-I safety: exchange create ACK + unknown confirm must not escalate to emergency market hedge."""
    from research_charts.hlm_live_real_execution_v1 import HlmLiveRealExecutor
    from research_charts.hlm_live_real_fallback_v1 import real_submit_prepared_with_fallback

    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    emergency = {"called": False}

    def _no_emergency(**kwargs):
        emergency["called"] = True
        return {"ok": False, "actual_exchange_writes": 1}

    monkeypatch.setattr(
        "research_charts.hlm_live_real_fallback_v1.execute_emergency_hedge_real",
        _no_emergency,
    )
    prep = {
        "ok": True,
        "order_link_id": "h:bb600d70:929d07d9",
        "body": {
            "side": "Sell",
            "orderType": "Market",
            "qty": "200",
            "positionIdx": 2,
            "triggerPrice": "0.05567",
            "triggerDirection": 2,
        },
    }
    ex = HlmLiveRealExecutor(order_manager=_OmStop([]))

    def _ambiguous_submit(p, *, symbol, setup_id):
        return {
            "ok": False,
            "exchange_success": True,
            "order_id": "hedge-oid-1",
            "actual_exchange_writes": 1,
            "confirm": {
                "ok": False,
                "status": "UNKNOWN_RECONCILIATION_REQUIRED",
                "reason": "conditional_open_order_not_found",
            },
            "request_body": prep["body"],
        }

    monkeypatch.setattr(ex, "submit_prepared_order", _ambiguous_submit)
    out = real_submit_prepared_with_fallback(
        ex,
        prep=prep,
        symbol="DOGEUSDT",
        setup_id="hlm-dogeusdt-baee881d",
        live_setup_id="hlm-dogeusdt-baee881d-live",
        long_qty=Decimal("400"),
        short_qty=Decimal("0"),
    )
    assert emergency["called"] is False
    assert out.get("ambiguous_ack_reconcile_only") is True
    assert out.get("actual_exchange_writes") == 1
    assert out.get("fallback") is None


def test_real_status_supersedes_manual_lab_prepared_mode():
    base = {"mode": "MANUAL_LAB_PREPARED", "simulation": True}
    sess = {
        "real_session_active": True,
        "entry_submit_status": "ORDER_CONFIRMED",
        "order_map": {},
        "hedge_lifecycle_p1hfg": {"hedge_state": "HEDGE_PENDING_TRIGGER"},
    }
    out = enrich_hlm_status_from_real_session(base, "DOGEUSDT", sess, lines=[])
    assert out["mode"] == "REAL_ACTIVE"
    assert out["simulation"] is False
    assert out["not_live_filled"] is False


def test_flat_release_terminalizes_hedge_lifecycle():
    session = {
        "real_session_active": True,
        "entry_submit_status": "ORDER_CONFIRMED",
        "order_map": {
            "live-entry": {"order_id": "e1"},
            "ll-h": {"order_id": "h1", "hedge_action": "hedge_open_50"},
        },
        "hedge_lifecycle_p1hfg": {
            "hedge_state": "HEDGE_PENDING_TRIGGER",
            "hedge_order_id": "h1",
        },
    }
    snap = {
        "ok": True,
        "long_qty": 0.0,
        "short_qty": 0.0,
        "open_orders_total": 0,
        "entry_open_matches": 0,
    }
    assert assess_flat_release_eligibility(session=session, exchange_snapshot=snap)["ok"] is True
    preview = {
        "real_session_active": True,
        "exchange_snapshot_ref": {"long_qty": "400", "short_qty": "0", "open_orders_count": 1},
        "readiness": {"long_size": "400"},
        "action_lines": [
            {
                "hedge_action": "hedge_open_50",
                "exchange_status": "ACTIVE",
                "exchange_order_id": "h1",
                "exchange_trigger_price": "0.04557",
            }
        ],
    }
    _apply_flat_session_release(
        session,
        preview=preview,
        mapping={"order_id": "e1"},
        meta={"outcome": FLAT_OUTCOME},
        exchange_snapshot=snap,
    )
    assert preview["exchange_snapshot_ref"]["long_qty"] == "0"
    assert preview["readiness"]["long_size"] == "0"
    assert preview["action_lines"][0].get("exchange_order_id") is None
    assert preview["action_lines"][0]["exchange_status"] == "DRAFT"
    assert session["hedge_lifecycle_p1hfg"].get("hedge_state") is None
    assert "ll-h" not in (session.get("order_map") or {})
    assert session.get("terminal_hedge_records")


def test_frontend_first_click_waits_for_hline_persist_marker():
    js = (DASHBOARD_ROOT / "static/js/research/research_charts.js").read_text(encoding="utf-8")
    assert "_pendingHlinePersist" in js
    assert "hlinePersistDone" in js
    assert "awaitHlmAssignReady" in js
    pane = (DASHBOARD_ROOT / "static/research_trp/chart.js").read_text(encoding="utf-8")
    assert "hedge_open_real" in pane