"""P1G — canonical REAL execution factory + transport (no live Bybit writes)."""

from __future__ import annotations

import json
from unittest.mock import MagicMock

import pytest

from fixed_cycle_hedge_bot.order_manager import BybitOrderManager, OrderPayload
from research_charts.hlm_canonical_execution_preflight_v1 import build_canonical_execution_preflight
from research_charts.hlm_canonical_order_manager_v1 import (
    CANONICAL_CLASS_ID,
    audit_order_manager_capabilities,
    load_canonical_order_manager_stub,
)
from research_charts.hlm_live_p6_real_gate_v1 import real_execution_armed
from research_charts.hlm_live_real_execution_v1 import HlmLiveRealExecutor
from research_charts.hlm_order_ownership_v1 import setup_order_link_id


def test_production_factory_is_canonical_class():
    om = load_canonical_order_manager_stub()
    caps = audit_order_manager_capabilities(om)
    assert caps["manager_class"] == CANONICAL_CLASS_ID
    assert not caps["missing_required_methods"]
    assert caps["is_legacy_vendor_class"] is False


def test_canonical_preflight_ok():
    pf = build_canonical_execution_preflight()
    assert pf.get("ok") is True
    assert "CANONICAL_ORDER_MANAGER_CLASS_MISMATCH" not in (pf.get("blockers") or [])


def test_legacy_vendor_fails_capability_audit():
    class LegacyVendorOM:
        pass

    caps = audit_order_manager_capabilities(LegacyVendorOM())
    assert caps["ok"] is False
    assert "place_limit_order" in caps["missing_required_methods"]


@pytest.mark.parametrize("entry_type", ["Limit", "Market"])
def test_long_entry_reaches_place_methods(entry_type, monkeypatch):
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    assert real_execution_armed()

    calls: list[str] = []

    class TransportOM(BybitOrderManager):
        def __init__(self):
            super().__init__("", "")
            self.last_post_error = None

        def place_limit_order(self, payload: OrderPayload):
            calls.append("place_limit_order")
            self._last_payload = payload
            return {"retCode": 0, "result": {"orderId": "oid-limit"}}

        def place_market_order(self, **kwargs):
            calls.append("place_market_order")
            return {"retCode": 0, "result": {"orderId": "oid-mkt"}}

        def fetch_open_orders(self, symbol, category="linear"):
            return []

    om = TransportOM()
    prep = {
        "ok": True,
        "order_link_id": setup_order_link_id("hlm-dogeusdt-baee881d", "main-long-open"),
        "body": {
            "side": "Buy",
            "qty": "400",
            "orderType": entry_type,
            "positionIdx": 1,
            "price": "0.05419" if entry_type == "Limit" else None,
            "timeInForce": "GTC",
        },
    }
    if entry_type == "Market":
        prep["body"].pop("price", None)
    ex = HlmLiveRealExecutor(order_manager=om)
    out = ex.submit_prepared_order(prep, symbol="DOGEUSDT", setup_id="hlm-dogeusdt-baee881d")
    assert out.get("actual_exchange_writes") == 1
    assert out.get("engine") == "order_engine.CentralOrderOperations"
    if entry_type == "Limit":
        assert "place_limit_order" in calls
        body = json.loads(om._last_payload.to_json())
        assert body["symbol"] == "DOGEUSDT"
        assert body["qty"] == "400.0" or body["qty"] == "400"
        assert body.get("price") == "0.05419"
        assert body.get("orderLinkId")
    else:
        assert "place_market_order" in calls


def test_conditional_stop_uses_central_ops_post(monkeypatch):
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")

    posts: list[str] = []

    class TransportOM(BybitOrderManager):
        def __init__(self):
            super().__init__("", "")

        def _post(self, path, body, timeout=10):
            posts.append(body)
            return {"retCode": 0, "result": {"orderId": "oid-cond"}}

        def fetch_open_orders(self, symbol, category="linear"):
            return []

    om = TransportOM()
    link = setup_order_link_id("hlm-dogeusdt-baee881d", "hedge-open-50")
    prep = {
        "ok": True,
        "order_link_id": link,
        "body": {
            "side": "Sell",
            "qty": "200",
            "orderType": "Market",
            "positionIdx": 2,
            "triggerPrice": "0.055",
            "triggerDirection": 2,
            "triggerBy": "LastPrice",
        },
    }
    out = HlmLiveRealExecutor(order_manager=om).submit_prepared_order(
        prep, symbol="DOGEUSDT", setup_id="hlm-dogeusdt-baee881d"
    )
    assert out.get("actual_exchange_writes") == 1
    assert posts
    body = json.loads(posts[0])
    assert body["triggerDirection"] == 2


def test_missing_methods_blocked_without_transport(monkeypatch):
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    om = MagicMock(spec=[])
    prep = {
        "ok": True,
        "order_link_id": setup_order_link_id("hlm-doge", "main-long-open"),
        "body": {"side": "Buy", "qty": "1", "orderType": "Limit", "price": "0.05", "positionIdx": 1},
    }
    out = HlmLiveRealExecutor(order_manager=om).submit_prepared_order(prep, symbol="DOGEUSDT", setup_id="hlm-doge")
    assert out.get("error") == "canonical_place_unavailable"
    assert out.get("actual_exchange_writes") == 0


def test_user_confirm_required_on_execute_start(monkeypatch, tmp_path):
    from research_charts.hlm_live_store_v1 import save_preview
    from research_charts.hlm_live_real_session_v1 import HlmLiveRealSession

    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    preview_root = tmp_path / "prev"
    preview_root.mkdir()
    preview = {
        "symbol": "DOGEUSDT",
        "live_setup_id": "hlm-doge-live",
        "status": "PREVIEW",
        "execution_locked": True,
        "live_armed": False,
        "strategy": {"planned_long_qty": "400", "entry_type": "Limit", "limit_price": "0.05"},
        "action_lines": [{"live_line_ref": "live-entry", "sim_drawing_id": "d1"}],
        "readiness": {"variant": "A", "long_size": "0", "short_size": "0"},
    }
    save_preview(preview, root=preview_root)
    sess = HlmLiveRealSession.open("DOGEUSDT", "hlm-doge-live", preview_root=preview_root)
    out = sess.execute_start(body={"symbol": "DOGEUSDT"})
    assert out.get("reason") == "user_confirm_required"