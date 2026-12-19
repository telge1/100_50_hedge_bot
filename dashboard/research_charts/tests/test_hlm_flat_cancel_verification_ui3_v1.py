"""UI-3 — read-only verification notes for flat owned-order cancel (policy unchanged)."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from hlm.reconciliation.flat_position_lifecycle import reconcile_flat_position_lifecycle_session
from hlm.reconciliation.reconciliation_runtime_ports import install_reconciliation_runtime_ports
from research_charts.hlm_live_pending_entry_v1 import pending_entry_session_active
from research_charts.hlm_live_real_emergency_v1 import cancel_all_setup_orders_real
from research_charts.hlm_order_ownership_v1 import order_belongs_to_setup, setup_order_link_id
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation


def _wire_pending_entry_port_only() -> None:
    install_reconciliation_runtime_ports(pending_entry_session_active=pending_entry_session_active)


def _flat_snap(**kw):
    base = {
        "ok": True,
        "long_qty": 0.0,
        "short_qty": 0.0,
        "open_orders_total": 0,
        "entry_open_matches": 0,
        "positions_ok": True,
        "open_orders_ok": True,
    }
    base.update(kw)
    return base


def test_cancel_all_setup_skips_foreign_order_link(monkeypatch):
    monkeypatch.setenv("HLM_TEST_ALLOW_EXCHANGE_MOCK", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    setup = "hlm-doge-ui3"
    foreign = setup_order_link_id("other-setup", "hedge-open")
    owned = setup_order_link_id(setup, "hedge-open")
    assert not order_belongs_to_setup(foreign, setup)
    assert order_belongs_to_setup(owned, setup)

    class _Om:
        def fetch_open_orders(self, symbol, category="linear"):
            return [
                {"orderId": "f1", "orderLinkId": foreign},
                {"orderId": "o1", "orderLinkId": owned},
            ]

    ex = MagicMock()
    ex._om_or_load.return_value = _Om()
    ex.cancel_setup_order.return_value = {"ok": True, "actual_exchange_writes": 1}
    out = cancel_all_setup_orders_real(ex, symbol="DOGEUSDT", setup_id=setup, live_setup_id=f"{setup}-live")
    assert out.get("ok") is True
    assert ex.cancel_setup_order.call_count == 1
    assert ex.cancel_setup_order.call_args.kwargs.get("order_link_id") == owned


def test_flat_reconcile_blocked_when_cancel_port_missing(monkeypatch, tmp_path):
    iso = apply_hlm_test_isolation(monkeypatch, tmp_path)
    _wire_pending_entry_port_only()
    monkeypatch.setattr(
        "hlm.reconciliation.flat_position_lifecycle._authoritative_exchange_flat_evidence",
        lambda *a, **k: True,
    )
    session = {
        "symbol": "DOGEUSDT",
        "live_setup_id": "hlm-doge-ui3-live",
        "real_session_active": True,
        "entry_submit_status": "ORDER_CONFIRMED",
        "order_map": {},
        "trade_generation": 1,
    }
    out = reconcile_flat_position_lifecycle_session(
        symbol="DOGEUSDT",
        live_setup_id="hlm-doge-ui3-live",
        session=session,
        executor=MagicMock(),
        exec_root=iso["real_exec"],
        exchange_snapshot=_flat_snap(open_orders_total=1, open_orders_ok=True),
    )
    cancel = out.get("owned_order_cancel") or {}
    assert cancel.get("skipped") == "cancel_port_missing" or cancel.get("ok") is False
    assert not out.get("released")
    assert out.get("reason") == "open_orders_remain"


def test_flat_reconcile_recheck_after_cancel_ok(monkeypatch, tmp_path):
    """Policy: cancel ok then prefetch must show flat open orders before release."""
    iso = apply_hlm_test_isolation(monkeypatch, tmp_path)
    monkeypatch.setenv("HLM_TEST_ALLOW_EXCHANGE_MOCK", "1")
    from research_charts.hlm_live_real_store_v1 import save_real_session

    session = {
        "symbol": "DOGEUSDT",
        "live_setup_id": "hlm-doge-ui3-live",
        "real_session_active": True,
        "entry_submit_status": "ORDER_CONFIRMED",
        "order_map": {"live_entry": {"order_id": "e1"}},
        "trade_generation": 1,
    }
    save_real_session(session, root=iso["real_exec"])

    def _fake_cancel(executor, *, symbol, setup_id, live_setup_id):
        return {"ok": True, "actual_exchange_writes": 1}

    from research_charts.hlm_reconciliation_runtime_shim_v1 import _wire_reconciliation_runtime_ports

    _wire_reconciliation_runtime_ports()
    install_reconciliation_runtime_ports(
        cancel_all_setup_orders_real=_fake_cancel,
        pending_entry_session_active=pending_entry_session_active,
    )
    monkeypatch.setattr(
        "hlm.reconciliation.flat_position_lifecycle.prefetch_exchange_snapshot",
        lambda *a, **k: _flat_snap(open_orders_total=1),
    )
    monkeypatch.setattr(
        "hlm.reconciliation.flat_position_lifecycle._authoritative_exchange_flat_evidence",
        lambda *a, **k: True,
    )
    out = reconcile_flat_position_lifecycle_session(
        symbol="DOGEUSDT",
        live_setup_id="hlm-doge-ui3-live",
        session=session,
        executor=MagicMock(),
        exec_root=iso["real_exec"],
        exchange_snapshot=_flat_snap(open_orders_total=2),
    )
    assert out.get("owned_order_cancel", {}).get("ok") is True
    assert not out.get("released")
    assert out.get("reason") == "open_orders_remain"