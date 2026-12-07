"""Full worker-chain integration: cancel authorize vs flat session release (isolated)."""

from __future__ import annotations

import json
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from research_charts.hlm_hedge_execution_v1 import process_p1hfg_tick
from research_charts.hlm_hedge_open_cancel_v1 import execute_open_hedge_cancel_batch
from research_charts.hlm_live_flat_position_reconcile_v1 import (
    FLAT_RECONCILE_STATUS,
    assess_flat_release_eligibility,
    reconcile_flat_position_lifecycle_session,
)
from research_charts.hlm_live_real_audit_v1 import audit_log_path
from research_charts.hlm_order_ownership_v1 import compact_order_link_id
from research_charts.hlm_authoritative_long_exit_evidence_v1 import persist_authoritative_long_exit_evidence
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation


def _stamp_full_long_exit(session: dict, preview: dict, *, entry_qty: str | None = None) -> None:
    qty = Decimal(entry_qty or str(preview["strategy"]["planned_long_qty"]))
    gen = int(session.get("entry_order_link_generation") or 1)
    session["authoritative_entry_fill_evidence"] = {
        "exec_time_ms": 1_700_000_000_000,
        "generation": gen,
        "cum_exec_qty": format(qty, "f"),
        "via": "test",
    }
    persist_authoritative_long_exit_evidence(
        session,
        preview=preview,
        cum_exit_qty=qty,
        entry_qty=qty,
        exec_ids=["test-long-exit"],
        last_exec_time_ms=9_000_000_000_000,
        via="test",
    )


@pytest.fixture
def env(tmp_path, monkeypatch):
    apply_hlm_test_isolation(monkeypatch, tmp_path)
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setenv("HLM_LIVE_MOCK_EXECUTION", "1")
    yield tmp_path


def _preview(*, setup: str = "hlm-dogeusdt-t") -> dict:
    return {
        "symbol": "DOGEUSDT",
        "bias": "LONG",
        "revision": 1,
        "live_setup_id": f"{setup}-live",
        "strategy": {"planned_long_qty": "500", "preparation_mode": "full_hedge"},
        "readiness": {"variant": "A", "data_source": "BYBIT_READONLY"},
        "action_lines": [
            {
                "live_line_ref": "hedge-50",
                "sim_drawing_id": "d-open",
                "hedge_action": "hedge_open_50",
                "trigger_direction": "down",
                "trigger_price_exchange": "0.0498",
            },
            {
                "live_line_ref": "close-25",
                "sim_drawing_id": "d-tp",
                "hedge_action": "hedge_close_25",
                "trigger_direction": "down",
                "trigger_price_exchange": "0.04592",
            },
        ],
    }


def _session_after_fill(*, setup: str, generation: int = 29) -> dict:
    link = compact_order_link_id(setup, "hedge-open-50", generation=generation)
    return {
        "symbol": "DOGEUSDT",
        "live_setup_id": f"{setup}-live",
        "real_session_active": True,
        "entry_submit_status": "ORDER_CONFIRMED",
        "entry_order_link_generation": generation,
        "order_map": {
            "hedge-50": {"order_id": "hedge-oid-1", "order_link_id": link},
        },
        "hedge_lifecycle_p1hfg": {
            "hedge_state": "HEDGE_PENDING_TRIGGER",
            "hedge_order_id": "hedge-oid-1",
        },
    }


def _positions_flat_bundle():
    return {
        "ok": True,
        "positions": {"ok": True, "long": [{"size": "0", "positionIdx": 1}], "short": []},
    }


def test_a_g29_regression_blocks_cancel_with_audit(env):
    setup = "hlm-dogeusdt-baee881d"
    preview = _preview(setup=setup)
    session = _session_after_fill(setup=setup)
    link = session["order_map"]["hedge-50"]["order_link_id"]
    hedge_open = [{"orderId": "hedge-oid-1", "orderLinkId": link, "orderStatus": "Untriggered", "side": "Sell"}]
    ex = MagicMock()
    ex.reconcile_positions.return_value = _positions_flat_bundle()
    ex.cancel_setup_order = MagicMock()
    out = process_p1hfg_tick(
        symbol="DOGEUSDT",
        live_setup_id=f"{setup}-live",
        setup_id=setup,
        preview=preview,
        session_doc=session,
        accounting=MagicMock(long_qty=Decimal("0"), short_qty=Decimal("0")),
        executor=ex,
        open_orders=hedge_open,
        open_orders_snapshot_ok=True,
        worker_run_reason="background_periodic",
    )
    assert out.get("actual_exchange_writes") == 0
    assert out.get("hedge_cancel", {}).get("blocked") is True
    ex.cancel_setup_order.assert_not_called()
    log = audit_log_path(symbol="DOGEUSDT", live_setup_id=f"{setup}-live")
    rows = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines() if line.strip()]
    dec = [r for r in rows if r.get("event_type") == "hedge_cancel_position_decision"][-1]
    assert dec.get("allow_hedge_open_cancel") is False


def test_b_true_long_exit_cancel_then_flat_reconcile(env, monkeypatch):
    setup = "hlm-dogeusdt-baee881d"
    sid = f"{setup}-live"
    preview = _preview(setup=setup)
    session = _session_after_fill(setup=setup)
    _stamp_full_long_exit(session, preview)
    link = session["order_map"]["hedge-50"]["order_link_id"]
    hedge_open = [{"orderId": "hedge-oid-1", "orderLinkId": link, "orderStatus": "Untriggered", "side": "Sell"}]
    ex = MagicMock()
    ex.reconcile_positions.return_value = _positions_flat_bundle()
    ex.cancel_setup_order.return_value = {
        "ok": True,
        "terminal_confirmed": True,
        "actual_exchange_writes": 1,
        "terminal": {"terminal_confirmed": True, "status": "Cancelled"},
    }

    tick1 = process_p1hfg_tick(
        symbol="DOGEUSDT",
        live_setup_id=sid,
        setup_id=setup,
        preview=preview,
        session_doc=session,
        accounting=MagicMock(long_qty=Decimal("0"), short_qty=Decimal("0")),
        executor=ex,
        open_orders=hedge_open,
        open_orders_snapshot_ok=True,
    )
    assert tick1.get("actual_exchange_writes") == 1
    assert session["order_map"].get("hedge-50") is None
    ex.cancel_setup_order.assert_called_once()

    flat_snap = {
        "ok": True,
        "symbol": "DOGEUSDT",
        "long_qty": 0.0,
        "short_qty": 0.0,
        "open_orders_total": 0,
        "entry_open_matches": 0,
        "positions_ok": True,
        "open_orders_ok": True,
    }
    assert assess_flat_release_eligibility(session=session, exchange_snapshot=flat_snap)["ok"]
    from research_charts.hlm_live_real_store_v1 import resolve_real_exec_dir, save_real_session

    root = resolve_real_exec_dir()
    save_real_session(session, root=root)
    flat = reconcile_flat_position_lifecycle_session(
        symbol="DOGEUSDT",
        live_setup_id=sid,
        session=session,
        executor=ex,
        exchange_snapshot=flat_snap,
        exec_root=root,
        strict_entry_fill_proof=False,
        operator="integration_test",
    )
    assert flat.get("released")
    assert session.get("entry_submit_status") == FLAT_RECONCILE_STATUS
    assert session.get("real_session_active") is False


def test_c_unknown_position_blocks_cancel(env):
    setup = "hlm-dogeusdt-t"
    session = _session_after_fill(setup=setup, generation=1)
    ex = MagicMock()
    ex.reconcile_positions.side_effect = RuntimeError("network")
    submits: list[str] = []
    out = process_p1hfg_tick(
        symbol="DOGEUSDT",
        live_setup_id=f"{setup}-live",
        setup_id=setup,
        preview=_preview(setup=setup),
        session_doc=session,
        accounting=MagicMock(long_qty=Decimal("0"), short_qty=Decimal("0")),
        executor=ex,
        open_orders=[],
        open_orders_snapshot_ok=True,
        submit_hedge_fn=lambda ref: submits.append(ref) or {"ok": True, "actual_exchange_writes": 1},
    )
    assert out.get("actual_exchange_writes") == 0
    assert submits == []
    ex.reconcile_positions.assert_called()


def test_d_batch_missing_position_assess_zero_writes(env):
    setup = "hlm-dogeusdt-t"
    link = compact_order_link_id(setup, "hedge-open-50", generation=1)
    session = {"order_map": {"hedge-50": {"order_id": "oid-h", "order_link_id": link}}}
    ex = MagicMock()
    ex.cancel_setup_order.return_value = {"ok": True, "actual_exchange_writes": 1}
    out = execute_open_hedge_cancel_batch(
        symbol="DOGEUSDT",
        setup_id=setup,
        live_setup_id=f"{setup}-live",
        session_doc=session,
        preview=_preview(setup=setup),
        open_orders=[{"orderId": "oid-h", "orderLinkId": link, "orderStatus": "Untriggered"}],
        executor=ex,
        allow_exchange_writes=True,
        position_assess=None,
    )
    assert out.get("actual_exchange_writes") == 0
    assert out.get("reason") == "hedge_cancel_blocked_missing_position_assess"
    ex.cancel_setup_order.assert_not_called()


def test_e_hedge_fill_partial_tp_path_preserved(env, monkeypatch):
    from research_charts.hlm_live_exchange_snapshot_v1 import LiveExchangeSnapshot

    snap = LiveExchangeSnapshot(
        symbol="DOGEUSDT",
        data_source="T",
        variant="B",
        long_qty=Decimal("500"),
        short_qty=Decimal("250"),
        long_avg=None,
        short_avg=None,
        planned_q0=Decimal("500"),
        open_orders=[],
        last_price=Decimal("0.05"),
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_order_prepare_v1.exchange_snapshot_for_preview",
        lambda p, b: snap,
    )
    setup = "hlm-dogeusdt-t"
    link = compact_order_link_id(setup, "hedge-open-50", generation=1)
    session = {
        "entry_submit_status": "ORDER_CONFIRMED",
        "order_map": {"hedge-50": {"order_id": "oid-h", "order_link_id": link}},
        "hedge_lifecycle_p1hfg": {
            "hedge_state": "HEDGE_PARTIALLY_FILLED",
            "hedge_order_id": "oid-h",
            "hedge_cum_filled_qty": "250",
            "first_tp_done": False,
        },
    }
    tp_calls: list[dict] = []

    def _tp(**kwargs):
        tp_calls.append(kwargs.get("prep") or kwargs)
        return {"ok": True, "actual_exchange_writes": 1}

    out = process_p1hfg_tick(
        symbol="DOGEUSDT",
        live_setup_id=f"{setup}-live",
        setup_id=setup,
        preview=_preview(setup=setup),
        session_doc=session,
        accounting=SimpleNamespace(long_qty=Decimal("500"), short_qty=Decimal("250")),
        submit_tp_fn=_tp,
        partial_tp_fill_confirmed=True,
        fresh_positions_fn=lambda **kw: {"long_qty": "500", "short_qty": "250"},
        open_orders=[],
        open_orders_snapshot_ok=True,
    )
    assert out.get("long_position_state") == "CONFIRMED_LONG_ACTIVE"
    assert tp_calls
    assert out.get("actual_exchange_writes", 0) >= 1