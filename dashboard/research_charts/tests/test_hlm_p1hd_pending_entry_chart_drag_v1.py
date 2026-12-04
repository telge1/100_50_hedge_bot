"""P1H-D — pending REAL limit entry overlay, bind, amend path, START guard."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

DASHBOARD_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(DASHBOARD_ROOT))

from research_charts.hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF  # noqa: E402
from research_charts.hlm_live_entry_overlay_v1 import build_real_limit_entry_overlay  # noqa: E402
from research_charts.hlm_live_pending_entry_v1 import (  # noqa: E402
    pending_entry_session_active,
    sync_pending_entry_order_binding,
)
from research_charts.hlm_live_service_v1 import validate_preview_doc  # noqa: E402

_SETUP = "hlm-dogeusdt-baee881d-live"


def test_overlay_pending_without_real_session_active():
    sess = {
        "entry_cancelled": False,
        "real_session_active": False,
        "pending_entry_session_active": True,
        "entry_submit_status": "EXCHANGE_ACCEPTED",
        "entry_limit_price_exchange": "0.05537",
        "order_map": {LIVE_ENTRY_REF: {"order_id": "oid-1", "order_link_id": "h:lnk:g2"}},
    }
    preview = {"strategy": {"entry_type": "Limit", "planned_long_qty": "200", "limit_price": "0.05537"}}
    open_orders = [
        {
            "orderId": "oid-1",
            "orderLinkId": "h:lnk:g2",
            "price": "0.05537",
            "qty": "200",
            "leavesQty": "200",
            "orderStatus": "New",
            "side": "Buy",
            "orderType": "Limit",
            "positionIdx": 1,
        }
    ]
    row = build_real_limit_entry_overlay(
        symbol="DOGEUSDT",
        setup_id=_SETUP,
        session=sess,
        open_orders=open_orders,
        preview=preview,
    )
    assert row is not None
    assert row["metadata"]["hlm_exit_kind"] == "long_limit_real"
    assert row["metadata"]["draggable"] is True
    assert row["metadata"]["pending_entry"] is True
    assert float(row["price"]) == pytest.approx(0.05537)


def test_sync_binds_order_id_from_link(monkeypatch, tmp_path):
    import research_charts.hlm_live_real_store_v1 as rs

    root = tmp_path / "exec"
    root.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(rs, "resolve_real_exec_dir", lambda: root)
    doc = {
        "entry_cancelled": False,
        "entry_submit_status": "EXCHANGE_ACCEPTED",
        "order_map": {LIVE_ENTRY_REF: {"order_id": "", "order_link_id": "h:abc:g2"}},
    }
    assert pending_entry_session_active(doc)
    open_orders = [
        {
            "orderId": "71a51520-new",
            "orderLinkId": "h:abc:g2",
            "price": "0.05550",
            "leavesQty": "200",
            "orderStatus": "New",
            "side": "Buy",
            "orderType": "Limit",
            "positionIdx": 1,
        }
    ]
    preview = {"symbol": "DOGEUSDT", "strategy": {"planned_long_qty": "200", "limit_price": "0.05537", "entry_type": "Limit"}}
    out = sync_pending_entry_order_binding(
        doc,
        symbol="DOGEUSDT",
        live_setup_id=_SETUP,
        open_orders=open_orders,
        preview=preview,
    )
    assert out["updated"] is True
    assert doc["order_map"][LIVE_ENTRY_REF]["order_id"] == "71a51520-new"
    assert doc["entry_limit_price_exchange"] == "0.0555"


def test_validate_blocks_start_while_pending(monkeypatch, tmp_path):
    import research_charts.hlm_live_real_store_v1 as rs

    root = tmp_path / "exec"
    root.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(rs, "resolve_real_exec_dir", lambda: root)
    rs.save_real_session(
        {
            "symbol": "DOGEUSDT",
            "live_setup_id": _SETUP,
            "real_session_active": False,
            "entry_submit_status": "EXCHANGE_ACCEPTED",
            "order_map": {LIVE_ENTRY_REF: {"order_link_id": "h:x"}},
        }
    )
    preview = {
        "symbol": "DOGEUSDT",
        "live_setup_id": _SETUP,
        "status": "PREVIEW",
        "execution_locked": True,
        "live_armed": False,
        "strategy": {"planned_long_qty": "200", "entry_type": "Limit", "limit_price": "0.05537", "preparation_mode": "entry_only"},
        "action_lines": [],
        "sync_state": {"status": "SYNCED", "reasons": []},
        "exchange_blockers": [],
        "policy_blockers": [],
        "real_arm_blockers": [],
    }
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    v = validate_preview_doc(preview)
    assert "PENDING_ENTRY_SESSION_ACTIVE" in (v.get("exchange_blockers") or [])
    assert v["ready_for_start"] is False


def test_frontend_drag_and_amend_hooks_present():
    js = (DASHBOARD_ROOT / "static/js/research/hlm_hedge_manager_v1.js").read_text(encoding="utf-8")
    chart = (DASHBOARD_ROOT / "static/research_trp/chart.js").read_text(encoding="utf-8")
    rc = (DASHBOARD_ROOT / "static/js/research/research_charts.js").read_text(encoding="utf-8")
    assert "long_limit_real" in chart
    assert "renderPendingRealEntry" in js
    assert "__HLM_PENDING_ENTRY_SESSION" in js
    assert "real_entry_amend" in rc
    assert "user_confirmed_immediate" in rc