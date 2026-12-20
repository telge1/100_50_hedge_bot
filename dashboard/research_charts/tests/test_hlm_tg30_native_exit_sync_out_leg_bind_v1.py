"""TG30: init_sync out['legs'] must retain native REST bind (post-bind session row)."""
from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[3]
_TRACE = (
    _REPO_ROOT
    / "dashboard/research_charts/user_data/hlm_execution_trace_v1"
    / "DOGEUSDT_hlm-dogeusdt-baee881d-live_e2e_execution_trace.jsonl"
)

_SYM = "DOGEUSDT"
_LIVE = "hlm-dogeusdt-baee881d-live"
_SETUP = "hlm-dogeusdt-baee881d"
_CE8 = "ce8fe64c-9cda-4543-80b7-c254bf760cf2"


def _trace_lists():
    before = after = None
    pos_preview = None
    for line in _TRACE.open():
        if '"trade_generation": 30' not in line:
            continue
        o = json.loads(line)
        ts = o.get("ts_utc", "")
        p = o.get("payload") or {}
        if o.get("event_type") == "bybit_response" and p.get("path") == "/v5/order/realtime":
            if ts.startswith("2026-12-20T17:01:13"):
                before = p["response"]["result"]["list"]
            if ts.startswith("2026-12-20T17:01:24.99"):
                after = p["response"]["result"]["list"]
        if ts == "2026-12-20T17:01:24.155Z" and o.get("event_type") == "reconcile_positions_outcome":
            pos_preview = p["positions_preview"]
    assert before and after and pos_preview
    return before, after, pos_preview


def _session():
    return {
        "symbol": _SYM,
        "live_setup_id": _LIVE,
        "trade_generation": 30,
        "real_session_active": True,
        "dynamic_exits_armed": False,
        "exit_legs": {},
        "confirmed_position_snapshot": {
            "status": "confirmed",
            "symbol": _SYM,
            "live_setup_id": _LIVE,
            "long_qty": "500",
            "short_qty": "0",
            "long_avg": "0.04936",
        },
    }


def _accounting():
    from research_charts.hlm_setup_ledger_v1 import HlmAccountingState

    return HlmAccountingState(
        symbol=_SYM,
        hedge_setup_id=_SETUP,
        original_main_position_qty=Decimal("500"),
        long_qty=Decimal("500"),
        short_qty=Decimal("0"),
        long_avg=Decimal("0.04936"),
        short_avg=Decimal("0"),
        realized_gross_pnl=Decimal("0"),
        fees_paid=Decimal("0"),
        funding_net=Decimal("0"),
        fill_count=1,
        ledger_revision="847d98969cbe78a0",
        data_source="HLM_LIVE_REAL",
        accounting_status="ok",
    )


def test_tg30_initial_long_tp_full_chain_carries_bound_order_id(monkeypatch):
    from research_charts.hlm_instrument_precision_v1 import prime_instrument_cache
    from research_charts.hlm_live_real_exit_lifecycle_v1 import plan_real_initial_long_tp_sync
    from research_charts.hlm_live_real_exit_leg_v1 import merge_worker_exit_legs
    from research_charts.hlm_live_real_exit_sync_v1 import sync_dynamic_exits_to_real_exchange
    from research_charts.hlm_order_authority_integration_v1 import resolve_order_ownership

    prime_instrument_cache(
        _SYM,
        {"symbol": _SYM, "tick_size": "0.00001", "qty_step": "1", "min_order_qty": "1", "price_scale": 5},
    )
    before, after, pos_preview = _trace_lists()
    sess = _session()
    legs_init: dict = {}
    preview = {
        "revision": 9,
        "live_setup_id": _LIVE,
        "lines": [{"hedge_action": "initial_long_tp", "price": 0.04961}],
    }

    class Ex:
        def submit_trading_stop_prep(self, prep, *, symbol, setup_id):
            return {
                "ok": True,
                "exchange_success": True,
                "actual_exchange_writes": 1,
                "confirm": {"order_status": "Submitted"},
            }

        def reconcile_positions(self, symbol):
            return {"ok": True, "positions": pos_preview}

    def _auth_ok(**_kw):
        return {
            "authorized": True,
            "enforcement": "on",
            "gate": {"action_id": "tc-INITIAL_LONG_TP_SYNC-1236a10eeafd"},
        }

    monkeypatch.setattr("research_charts.hlm_live_p6_real_gate_v1.real_execution_armed", lambda: True)
    monkeypatch.setattr("research_charts.hlm_live_real_exit_sync_v1.real_execution_armed", lambda: True)
    monkeypatch.setattr(
        "research_charts.hlm_live_real_initial_tp_authorization_v1.initial_long_tp_worker_writes_authorized",
        _auth_ok,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_partial_tp_bind_v1.fetch_open_order_rows",
        lambda *a, **k: list(after),
    )
    monkeypatch.setattr("research_charts.hlm_live_real_exit_sync_v1.append_audit_event", lambda *a, **k: None)
    monkeypatch.setattr(
        "research_charts.hlm_live_real_exit_lifecycle_v1.build_real_exit_levels",
        lambda **_kw: {
            "exit_phase": "initial",
            "long_tp_price": "0.04961",
            "short_sl_price": None,
        },
    )

    prep = plan_real_initial_long_tp_sync(
        symbol=_SYM,
        setup_id=_SETUP,
        session_doc=sess,
        preview=preview,
        ledger=_accounting(),
        position_snapshot=None,
        existing_legs=legs_init,
    )
    assert prep.get("ok")

    init_sync = sync_dynamic_exits_to_real_exchange(
        symbol=_SYM,
        setup_id=_SETUP,
        accounting=prep["accounting"],
        position_snapshot=None,
        existing_legs=legs_init,
        live_setup_id=_LIVE,
        executor=Ex(),
        exit_levels=prep.get("exit_levels"),
        sync_plan=prep.get("sync_plan"),
        composite_exit_revision=prep.get("composite_exit_revision"),
        session_doc=sess,
        open_orders=list(before),
        open_orders_snapshot_ok=True,
        preview=preview,
    )

    sess_leg = (sess.get("exit_legs") or {}).get("long_tp") or {}
    out_leg = (init_sync.get("legs") or {}).get("long_tp") or {}

    assert sess_leg.get("order_id") == _CE8
    assert sess_leg.get("native_order_bound") is True
    assert out_leg.get("order_id") == _CE8
    assert out_leg.get("native_order_bound") is True

    merged = merge_worker_exit_legs(
        legs_init,
        init_sync,
        symbol=_SYM,
        session_doc=sess,
        accounting=_accounting(),
        exit_levels=prep.get("exit_levels"),
        composite_exit_revision=prep.get("composite_exit_revision"),
        executor=Ex(),
    )
    sess["exit_legs"] = merged
    assert (merged.get("long_tp") or {}).get("order_id") == _CE8

    own = resolve_order_ownership(
        {"symbol": _SYM, "order_id": _CE8, "order_link_id": ""},
        session_doc=sess,
    )
    assert own.get("ownership") == "owned"