"""g26/g29 hedge-cancel recurrence matrix (isolated, no production writes)."""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from research_charts.hlm_hedge_cancel_position_confirm_v1 import (
    CONFIRMED_LONG_ACTIVE,
    CONFIRMED_LONG_FLAT,
    POSITION_STALE,
    POSITION_UNKNOWN,
    resolve_long_position_for_hedge_tick,
)
from research_charts.hlm_hedge_execution_v1 import process_p1hfg_tick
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


def _preview(*, q0: str = "500") -> dict:
    return {
        "symbol": "DOGEUSDT",
        "bias": "LONG",
        "revision": 1,
        "live_setup_id": "hlm-dogeusdt-t-live",
        "strategy": {"planned_long_qty": q0, "preparation_mode": "full_hedge"},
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


def _g29_session() -> dict:
    setup = "hlm-dogeusdt-baee881d"
    link = compact_order_link_id(setup, "hedge-open-50", generation=29)
    return {
        "live_setup_id": f"{setup}-live",
        "real_session_active": True,
        "entry_submit_status": "ORDER_CONFIRMED",
        "order_map": {
            "hedge-50": {"order_id": "1d91cf74-0000-4000-8000-000000000001", "order_link_id": link},
        },
        "hedge_lifecycle_p1hfg": {
            "hedge_state": "HEDGE_PENDING_TRIGGER",
            "hedge_order_id": "1d91cf74-0000-4000-8000-000000000001",
        },
    }


def test_g29_periodic_stale_zero_long_blocks_cancel(env):
    """Fill → hedge mapped → accounting/REST long 0 while entry still confirmed."""
    setup = "hlm-dogeusdt-baee881d"
    session = _g29_session()
    ex = MagicMock()
    ex.reconcile_positions.return_value = {
        "ok": True,
        "positions": {"ok": True, "long": [{"size": "0", "positionIdx": 1}], "short": []},
    }
    ex.cancel_setup_order = MagicMock()
    out = process_p1hfg_tick(
        symbol="DOGEUSDT",
        live_setup_id=f"{setup}-live",
        setup_id=setup,
        preview=_preview(),
        session_doc=session,
        accounting=MagicMock(long_qty=Decimal("0"), short_qty=Decimal("0")),
        executor=ex,
        open_orders=[],
        open_orders_snapshot_ok=True,
        worker_run_reason="background_periodic",
    )
    assert out.get("actual_exchange_writes") == 0
    assert out.get("hedge_cancel", {}).get("blocked") is True
    assert out.get("long_position_state") == POSITION_STALE
    ex.cancel_setup_order.assert_not_called()
    log = audit_log_path(symbol="DOGEUSDT", live_setup_id=f"{setup}-live")
    assert log.is_file()
    rows = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert any(r.get("event_type") == "hedge_cancel_position_decision" for r in rows)
    dec = [r for r in rows if r.get("event_type") == "hedge_cancel_position_decision"][-1]
    assert dec.get("allow_hedge_open_cancel") is False
    assert dec.get("cancel_path") == "p1hfh_process_tick"


def test_a_rest_long_active_blocks_cancel(env):
    setup = "hlm-dogeusdt-t"
    session = _g29_session()
    session["live_setup_id"] = f"{setup}-live"
    ex = MagicMock()
    ex.reconcile_positions.return_value = {
        "ok": True,
        "positions": {"ok": True, "long": [{"size": "500", "positionIdx": 1}], "short": []},
    }
    assess = resolve_long_position_for_hedge_tick(
        symbol="DOGEUSDT",
        session_doc=session,
        preview=_preview(),
        accounting_long=Decimal("0"),
        accounting_short=Decimal("0"),
        fresh_positions_fn=None,
        executor=ex,
    )
    assert assess["state"] == CONFIRMED_LONG_ACTIVE
    assert not assess["allow_hedge_open_cancel"]


def test_b_position_unknown_blocks_cancel(env):
    setup = "hlm-dogeusdt-t"
    link = compact_order_link_id(setup, "hedge-open-50", generation=1)
    session = {
        "live_setup_id": f"{setup}-live",
        "entry_submit_status": "ORDER_CONFIRMED",
        "order_map": {"hedge-50": {"order_id": "x", "order_link_id": link}},
        "hedge_lifecycle_p1hfg": {"hedge_state": "HEDGE_PENDING_TRIGGER", "hedge_order_id": "x"},
    }
    ex = MagicMock()
    ex.reconcile_positions.return_value = {"ok": False, "reason": "stale_rest", "positions": {"ok": False}}
    assess = resolve_long_position_for_hedge_tick(
        symbol="DOGEUSDT",
        session_doc=session,
        preview=_preview(),
        accounting_long=Decimal("0"),
        accounting_short=Decimal("0"),
        fresh_positions_fn=None,
        executor=ex,
    )
    assert assess["state"] == POSITION_UNKNOWN
    assert not assess["allow_hedge_open_cancel"]


def test_c_conflicting_ws_rest_blocks_cancel(env):
    """Worker probe long — fast-path active long, no REST on create hot path, no cancel."""
    session = _g29_session()
    ex = MagicMock()
    ex.reconcile_positions.return_value = {
        "ok": True,
        "positions": {"ok": True, "long": [{"size": "0", "positionIdx": 1}], "short": []},
    }
    assess = resolve_long_position_for_hedge_tick(
        symbol="DOGEUSDT",
        session_doc=session,
        preview=_preview(),
        accounting_long=Decimal("0"),
        accounting_short=Decimal("0"),
        fresh_positions_fn=lambda **kw: {"long_qty": "500", "short_qty": "0", "source": "worker_position_probe"},
        executor=ex,
    )
    assert assess["state"] == CONFIRMED_LONG_ACTIVE
    assert assess["long_qty"] == Decimal("500")
    assert not assess["allow_hedge_open_cancel"]
    ex.reconcile_positions.assert_not_called()


def test_d_confirmed_flat_still_cancels(env):
    setup = "hlm-dogeusdt-t"
    preview = _preview()
    link = compact_order_link_id(setup, "hedge-open-50", generation=1)
    session = {
        "live_setup_id": f"{setup}-live",
        "real_session_active": True,
        "entry_submit_status": "ORDER_CONFIRMED",
        "order_map": {"hedge-50": {"order_id": "oid-h", "order_link_id": link}},
        "hedge_lifecycle_p1hfg": {"hedge_state": "HEDGE_PENDING_TRIGGER", "hedge_order_id": "oid-h"},
    }
    _stamp_full_long_exit(session, preview)
    open_orders = [{"orderId": "oid-h", "orderLinkId": link, "orderStatus": "Untriggered", "side": "Sell"}]
    ex = MagicMock()
    ex.reconcile_positions.return_value = {
        "ok": True,
        "positions": {"ok": True, "long": [], "short": []},
    }
    ex.cancel_setup_order.return_value = {
        "ok": True,
        "terminal_confirmed": True,
        "actual_exchange_writes": 1,
        "terminal": {"terminal_confirmed": True, "status": "Cancelled"},
    }
    out = process_p1hfg_tick(
        symbol="DOGEUSDT",
        live_setup_id=f"{setup}-live",
        setup_id=setup,
        preview=preview,
        session_doc=session,
        accounting=MagicMock(long_qty=Decimal("0"), short_qty=Decimal("0")),
        executor=ex,
        open_orders=open_orders,
        open_orders_snapshot_ok=True,
    )
    assert out.get("long_position_state") == CONFIRMED_LONG_FLAT
    assert out.get("actual_exchange_writes") == 1
    ex.cancel_setup_order.assert_called_once()


def test_e_hedge_fill_reaches_partial_tp_submit(env, monkeypatch):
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

    def _tp(prep):
        tp_calls.append(prep)
        return {"ok": True, "actual_exchange_writes": 1}

    out = process_p1hfg_tick(
        symbol="DOGEUSDT",
        live_setup_id=f"{setup}-live",
        setup_id=setup,
        preview=_preview(),
        session_doc=session,
        accounting=MagicMock(long_qty=Decimal("500"), short_qty=Decimal("250")),
        submit_tp_fn=_tp,
        partial_tp_fill_confirmed=True,
        fresh_positions_fn=lambda **kw: {"long_qty": "500", "short_qty": "250"},
    )
    assert out.get("long_position_state") == CONFIRMED_LONG_ACTIVE
    assert tp_calls


def test_f_mapped_hedge_without_session_fill_proof_blocks(env):
    """Hole class: session no longer implies fill but hedge mapping remains."""
    setup = "hlm-dogeusdt-baee881d"
    link = compact_order_link_id(setup, "hedge-open-50", generation=29)
    session = {
        "live_setup_id": f"{setup}-live",
        "real_session_active": False,
        "entry_submit_status": "EXCHANGE_ACCEPTED",
        "order_map": {"hedge-50": {"order_id": "oid-h", "order_link_id": link}},
        "hedge_lifecycle_p1hfg": {"hedge_state": "HEDGE_PENDING_TRIGGER", "hedge_order_id": "oid-h"},
    }
    ex = MagicMock()
    ex.reconcile_positions.return_value = {
        "ok": True,
        "positions": {"ok": True, "long": [{"size": "0", "positionIdx": 1}], "short": []},
    }
    ex.cancel_setup_order = MagicMock()
    out = process_p1hfg_tick(
        symbol="DOGEUSDT",
        live_setup_id=f"{setup}-live",
        setup_id=setup,
        preview=_preview(),
        session_doc=session,
        accounting=MagicMock(long_qty=Decimal("0"), short_qty=Decimal("0")),
        executor=ex,
        open_orders=[],
        open_orders_snapshot_ok=True,
    )
    assert out.get("long_position_state") == POSITION_UNKNOWN
    assert out.get("actual_exchange_writes") == 0
    ex.cancel_setup_order.assert_not_called()