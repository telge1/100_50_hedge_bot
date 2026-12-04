"""P1HE-GB — entry overlay exclusivity (prepared vs REAL pending)."""

from __future__ import annotations

import json
from unittest.mock import MagicMock

import pytest

from research_charts.hlm_entry_drag_frontend_audit_v1 import ingest_frontend_drag_audit
from research_charts.hlm_entry_overlay_exclusivity_v1 import (
    entry_coordination_active,
    strip_conflicting_entry_overlays,
)
from research_charts.hlm_exit_overlays_v1 import overlay_id
from research_charts.hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
from research_charts.hlm_live_entry_overlay_v1 import append_real_limit_entry_overlay
from research_charts.hlm_sim_overlays_v1 import append_manual_lab_prepared_overlays


def _prepared_row(setup: str = "hlm-dogeusdt-baee881d") -> dict:
    return {
        "id": overlay_id(setup, "long_limit_prepared"),
        "metadata": {"hlm_exit_kind": "long_limit_prepared", "hlm_system": True},
    }


def _real_row(setup: str = "hlm-dogeusdt-baee881d", gen: int = 5) -> dict:
    return {
        "id": overlay_id(setup, "long_limit_real"),
        "metadata": {
            "hlm_exit_kind": "long_limit_real",
            "entry_order_link_generation": gen,
            "hlm_system": True,
        },
    }


def test_coordination_active_when_pending():
    doc = {
        "entry_submit_status": "EXCHANGE_ACCEPTED",
        "order_map": {LIVE_ENTRY_REF: {"order_id": "x"}},
    }
    assert entry_coordination_active(doc)


def test_strip_prepared_when_pending():
    setup = "hlm-dogeusdt-baee881d"
    sess = {
        "symbol": "DOGEUSDT",
        "live_setup_id": f"{setup}-live",
        "entry_submit_status": "EXCHANGE_ACCEPTED",
        "order_map": {LIVE_ENTRY_REF: {"order_id": "o1", "order_link_id": "h:1:g5"}},
        "entry_order_link_generation": 5,
    }
    out = strip_conflicting_entry_overlays(
        [_prepared_row(setup), _real_row(setup, 5)],
        hedge_setup_id=setup,
        session=sess,
        open_orders=[
            {
                "orderId": "o1",
                "orderLinkId": "h:1:g5",
                "orderStatus": "New",
                "leavesQty": "200",
                "price": "0.05402",
            }
        ],
    )
    kinds = {(o.get("metadata") or {}).get("hlm_exit_kind") for o in out}
    assert "long_limit_prepared" not in kinds
    assert "long_limit_real" in kinds


def test_append_manual_lab_skips_prepared_when_session_pending(monkeypatch):
    setup = "hlm-dogeusdt-baee881d"
    status = {
        "mode": "MANUAL_LAB_PREPARED",
        "symbol": "DOGEUSDT",
        "hedge_setup_id": setup,
        "manual_sim_lab": {
            "pending_entry": {"status": "PREPARED_SIM", "order_type": "Limit", "limit_price": "0.05"},
        },
        "pending_entry_session_active": True,
    }

    def _fake_load(sym, sid):
        return {
            "symbol": sym,
            "live_setup_id": sid,
            "entry_submit_status": "EXCHANGE_ACCEPTED",
            "order_map": {LIVE_ENTRY_REF: {"order_id": "o"}},
            "entry_order_link_generation": 4,
        }

    monkeypatch.setattr(
        "research_charts.hlm_live_real_store_v1.load_real_session",
        _fake_load,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_store_v1.live_setup_id_from_hedge",
        lambda s: f"{s}-live",
    )
    rows = append_manual_lab_prepared_overlays([], status=status)
    assert rows == []


def test_frontend_drag_audit_append(monkeypatch, tmp_path):
    monkeypatch.setenv("HLM_TEST_ISOLATION_ROOT", str(tmp_path))
    from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation

    apply_hlm_test_isolation(monkeypatch, tmp_path / "iso")
    out = ingest_frontend_drag_audit(
        {
            "symbol": "DOGEUSDT",
            "live_setup_id": "hlm-dogeusdt-baee881d-live",
            "phase": "release_blocked_local",
            "local_blocker": "test",
            "will_dispatch": False,
        }
    )
    assert out.get("ok")
    path = out.get("path")
    assert path and json.loads(open(path).readline()).get("local_blocker") == "test"


def test_readonly_open_order_includes_price(monkeypatch):
    from research_charts import hlm_bybit_readonly_v1 as ro
    import research_charts.hlm_canonical_order_manager_v1 as cam

    class _Om:
        def fetch_open_orders_direct(self, sym, order_filter="Order", timeout=5):
            if str(order_filter or "") == "StopOrder":
                return []
            return [
                {
                    "info": {
                        "orderId": "abc",
                        "orderLinkId": "h:1:g5",
                        "orderStatus": "New",
                        "price": "0.05402",
                        "updatedTime": "1796377530000",
                        "qty": "200",
                        "leavesQty": "200",
                        "cumExecQty": "0",
                        "symbol": "DOGEUSDT",
                        "side": "Buy",
                        "positionIdx": 1,
                        "orderType": "Limit",
                    }
                }
            ]

    om = _Om()
    loader = lambda **kwargs: om  # noqa: E731
    monkeypatch.setattr(ro, "_load_order_manager", lambda: om)
    monkeypatch.setattr(cam, "load_canonical_order_manager", loader)
    bundle = ro.fetch_open_orders("DOGEUSDT")
    row = bundle["orders"][0]
    assert row.get("price") == "0.05402"
    assert row.get("updatedTime") == "1796377530000"