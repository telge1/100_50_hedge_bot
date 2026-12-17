"""TG5 complete lifecycle E2E (mock transport only) + accounting-pending START block."""

from __future__ import annotations

import json
import sys
import time
from decimal import Decimal
from pathlib import Path

import pytest

DASHBOARD_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(DASHBOARD_ROOT.parent))
sys.path.insert(0, str(DASHBOARD_ROOT))
sys.path.insert(0, str(DASHBOARD_ROOT / "research_charts" / "scripts"))

from research_charts.hlm_exit_phase_v1 import persist_initial_long_tp
from research_charts.hlm_flat_accounting_recovery_v1 import (
    FLAT_ACCOUNTING_RECOVERY_PENDING_STATUS,
    maybe_finalize_flat_accounting_recovery_at_worker_tick,
)
from research_charts.hlm_hedge_service_v1 import assign_hedge_action
from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache
from research_charts.hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
from research_charts.hlm_live_flat_position_reconcile_v1 import (
    FLAT_RECONCILE_STATUS,
    build_flat_reconcile_snapshot,
    positions_bundle_from_exchange_quantities,
    reconcile_flat_position_lifecycle_session,
)
from research_charts.hlm_live_real_execution_v1 import HlmLiveRealExecutor
from research_charts.hlm_live_real_session_v1 import HlmLiveRealSession
from research_charts.hlm_live_real_store_v1 import load_real_session, save_real_session
from research_charts.hlm_live_service_v1 import live_prepare, live_reprepare_orders
from research_charts.hlm_live_store_v1 import load_preview, save_preview
from research_charts.hlm_order_ownership_v1 import setup_order_link_id
from research_charts.hlm_order_authority_v1 import ingest_ws_order_row
from research_charts.hlm_safe_reset_setup_v1 import safe_reset_setup
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from research_charts.hlm_setup_actions_v1 import HEDGE_CLOSE_25, HEDGE_OPEN_50, MAIN_LONG_OPEN
from research_charts.hlm_setup_ledger_v1 import HlmSetupFill, apply_fill, replay_ledger
from research_charts.hlm_worker_engine_v1 import HlmWorkerEngine
from research_charts.hlm_worker_execution_accounting_recovery_v1 import clear_recovery_cooldown_for_tests
from research_charts.hlm_worker_status_v1 import save_worker_status
from research_charts.workspace_session import reset_workspace_for_tests
from hlm_p5_fake_exchange_v1 import P5IncidentFakeOM
from research_charts.tests.test_hlm_clean_start_worker_generation_full_backend_lifecycle_v1 import (
    _LONG_QTY,
    _patch_session_start,
    _seed_worker_ledger,
)
from research_charts.tests.test_hlm_tg5_trade_retirement_correction_v1 import (
    _tg5_active_session,
    _tg5_pa_stale_accounting,
)

_SYM = "DOGEUSDT"
_SID = "hlm-dogeusdt-baee881d-live"
_BASE = "hlm-dogeusdt-baee881d"
_TG = 5
_ENTRY_GEN = 2
_ENTRY_LINK = setup_order_link_id(_BASE, "live-entry", generation=_ENTRY_GEN)
_ENTRY_OID = "entry-oid"
_TP_OID = "tp-oid"
_TP_REF = "ll-partial"
_PARTIAL_CLOSE = "125"
_SHORT_AFTER_TP = "125"
_HEDGE_QTY = "250"
_DOGE = {"symbol": _SYM, "tick_size": "0.00001", "qty_step": "1", "min_order_qty": "1", "price_scale": 5}


def _flat_recovery_om() -> P5IncidentFakeOM:
    return P5IncidentFakeOM()


def _patch_flat_exchange(monkeypatch) -> None:
    monkeypatch.setattr(
        "research_charts.hlm_safe_reset_setup_v1._live_exchange_gate_reads_allowed",
        lambda: True,
    )
    monkeypatch.setattr(
        "research_charts.hlm_bybit_readonly_v1.fetch_positions",
        lambda sym: {"ok": True, "long": [], "short": []},
    )
    monkeypatch.setattr(
        "research_charts.hlm_bybit_readonly_v1.fetch_open_orders",
        lambda sym: {"ok": True, "orders": []},
    )
    monkeypatch.setattr(
        "research_charts.hlm_bybit_readonly_v1.private_read_status",
        lambda: {"private_read_enabled": True},
    )


def _ready_worker() -> None:
    save_worker_status(
        {
            "worker_online": True,
            "hlm_execution_status": "OK",
            "ws": {"connected": True, "authenticated": True},
            "setup_state": {},
        }
    )


def _seed_draft_hedge_lines(ws) -> list[str]:
    actions = [
        ("hedge_open_50", 0.04769),
        ("hedge_close_25", 0.04805),
        ("re_hedge_50", 0.04775),
    ]
    ids: list[str] = []
    for action, price in actions:
        d = ws._trp["make_hline"](symbol=_SYM, price=float(price), created_on_timeframe="5m")
        ws.drawings.add_drawing(d)
        ws.persist_drawings()
        assign_hedge_action(ws, drawing_id=d.drawing_id, hedge_action=action, trigger_direction="down")
        meta = dict(ws.drawings.get_drawing(d.drawing_id).metadata or {})
        meta["hedge_setup_id"] = _BASE
        updated = ws._trp["dc_replace"](ws.drawings.get_drawing(d.drawing_id), metadata=meta)
        ws.drawings.update_drawing(updated)
        ws.persist_drawings()
        ids.append(d.drawing_id)
    return ids


def _seed_worker_500_125() -> HlmWorkerEngine:
    """TG5-class stale ledger (500/125) on disk — maybe_finalize reloads worker state from ledger."""
    _seed_worker_ledger(trade_generation=_TG)
    engine = HlmWorkerEngine()
    engine._require_full = True
    st = engine.ensure_setup(_SYM, _BASE)
    st.recorded_trade_generation = _TG
    ledger = replay_ledger([], hedge_setup_id=_BASE, symbol=_SYM, data_source="WORKER")
    seen: set[str] = set()
    fill_specs = (
        ("tg5-long-open", _ENTRY_OID, MAIN_LONG_OPEN, "Buy", 1, _LONG_QTY, "0.04587"),
        ("tg5-hedge-open", "hedge-oid", HEDGE_OPEN_50, "Sell", 2, _HEDGE_QTY, "0.04670"),
    )
    st.fills = []
    for exec_id, oid, action, side, idx, qty, px in fill_specs:
        fill = HlmSetupFill(
            hedge_setup_id=_BASE,
            symbol=_SYM,
            execution_id=exec_id,
            order_id=oid,
            order_link_id=None,
            timestamp="2026-12-17T12:58:00Z",
            side=side,
            position_idx=idx,
            action=action,
            qty=Decimal(qty),
            fill_price=Decimal(px),
            fee=Decimal("0.01"),
            fee_currency="USDT",
            data_source="WORKER",
        )
        apply_fill(ledger, fill, seen=seen)
        st.fills.append(fill)
    st.accounting = ledger
    engine._persist_fills(st)
    return engine


def _tg5_exchange_flat_session() -> dict:
    sess = _tg5_active_session()
    sess["entry_order_link_generation"] = _ENTRY_GEN
    sess["order_map"] = {
        LIVE_ENTRY_REF: {
            "order_id": _ENTRY_OID,
            "order_link_id": _ENTRY_LINK,
            "exchange_status": "Filled",
        },
        _TP_REF: {
            "hedge_action": "hedge_close_25",
            "exchange_status": "FILLED",
            "order_id": _TP_OID,
            "order_link_id": setup_order_link_id(_BASE, "hedge-close-25", generation=_ENTRY_GEN),
        },
    }
    sess["position_authority"] = _tg5_pa_stale_accounting()
    return sess


def _terminalize_owned_orders(sess: dict) -> None:
    ingest_ws_order_row(
        {
            "symbol": _SYM,
            "orderId": _ENTRY_OID,
            "orderLinkId": _ENTRY_LINK,
            "orderStatus": "Filled",
            "cumExecQty": _LONG_QTY,
            "updatedTime": str(int(time.time() * 1000)),
        }
    )
    ingest_ws_order_row(
        {
            "symbol": _SYM,
            "orderId": _TP_OID,
            "orderLinkId": "",
            "orderStatus": "Filled",
            "cumExecQty": _PARTIAL_CLOSE,
            "qty": _PARTIAL_CLOSE,
            "leavesQty": "0",
            "avgPrice": "0.04767",
            "side": "Buy",
            "positionIdx": 2,
            "updatedTime": str(int(time.time() * 1000)),
        }
    )


def _attach_external_close_attributions(sess: dict) -> None:
    sess["attributed_external_closures"] = [
        {
            "trade_generation": _TG,
            "order_id": "ext-short-close",
            "exec_id": "tg5-short-close",
            "operator": "tg5_e2e",
            "classification": "external_manual_close",
        },
        {
            "trade_generation": _TG,
            "order_id": "ext-long-close",
            "exec_id": "tg5-long-close",
            "operator": "tg5_e2e",
            "classification": "external_manual_close",
        },
    ]


def _attach_recovery_executions(om: P5IncidentFakeOM) -> None:
    om.add_simulated_execution(
        {
            "symbol": _SYM,
            "execId": "tg5-long-close",
            "orderId": "ext-long-close",
            "orderLinkId": "",
            "execType": "Trade",
            "execQty": _LONG_QTY,
            "execPrice": "0.04750",
            "side": "Sell",
            "positionIdx": 1,
        }
    )
    om.add_simulated_execution(
        {
            "symbol": _SYM,
            "execId": "tg5-short-close",
            "orderId": "ext-short-close",
            "orderLinkId": "",
            "execType": "Trade",
            "execQty": _SHORT_AFTER_TP,
            "execPrice": "0.04740",
            "side": "Buy",
            "positionIdx": 2,
        }
    )


def _reconcile_exchange_flat(
    *,
    sess: dict,
    om: P5IncidentFakeOM,
    worker_state,
) -> dict:
    positions_bundle = positions_bundle_from_exchange_quantities(
        symbol=_SYM, long_qty=Decimal("0"), short_qty=Decimal("0")
    )
    open_orders_bundle = {"ok": True, "orders": []}
    exchange_snapshot = build_flat_reconcile_snapshot(
        symbol=_SYM,
        live_setup_id=_SID,
        session=sess,
        positions_bundle=positions_bundle,
        open_orders_bundle=open_orders_bundle,
    )
    executor = HlmLiveRealExecutor(order_manager=om)
    return reconcile_flat_position_lifecycle_session(
        symbol=_SYM,
        live_setup_id=_SID,
        session=sess,
        executor=executor,
        exchange_snapshot=exchange_snapshot,
        positions_bundle=positions_bundle,
        open_orders_bundle=open_orders_bundle,
        worker_state=worker_state,
        worker_accounting={
            "long_qty": format(worker_state.accounting.long_qty, "f"),
            "short_qty": format(worker_state.accounting.short_qty, "f"),
        },
    )


@pytest.fixture
def tg5_e2e_env(tmp_path, monkeypatch):
    layout = apply_hlm_test_isolation(monkeypatch, tmp_path / "tg5_e2e")
    worker_dir = layout["ud"] / "hlm_worker"
    worker_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr("research_charts.hlm_worker_status_v1.worker_data_dir", lambda: worker_dir)
    import research_charts.hlm_setup_registry_v1 as reg

    reg._registry_path = lambda: layout["ud"] / "hlm_symbol_setups.json"
    (layout["ud"] / "hlm_symbol_setups.json").write_text(json.dumps({_SYM: _BASE}), encoding="utf-8")
    monkeypatch.setenv("POOLS_OB_DELTA_BOT_ROOT", "/home/telgenbuescher/projects/pools+ob+delta_bot")
    monkeypatch.setenv("HLM_TEST_ALLOW_EXCHANGE_MOCK", "1")
    monkeypatch.setenv("HLM_LIVE_PREVIEW_ENABLED", "1")
    monkeypatch.setenv("HLM_LIVE_READINESS_MOCK", "1")
    monkeypatch.setenv("HLM_ALLOW_STATE_WRITES", "1")
    monkeypatch.setenv("HLM_ALLOW_ACCOUNTING_RECOVERY_TEST_OM", "1")
    monkeypatch.setenv("HLM_PRIVATE_READ_ENABLED", "1")
    monkeypatch.setenv("HLM_DEV_MODE", "1")
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_ENABLED", "1")
    clear_recovery_cooldown_for_tests()
    clear_instrument_cache_for_tests()
    prime_instrument_cache(_SYM, _DOGE)
    persist_initial_long_tp(hedge_setup_id=_BASE, symbol=_SYM, price=Decimal("0.04810"))
    monkeypatch.setattr(
        "research_charts.hlm_live_order_terminal_v1.resolve_order_terminal",
        lambda *a, **k: {"ok": True, "terminal_confirmed": True, "status": "Filled"},
    )
    ws = reset_workspace_for_tests()
    _ready_worker()
    _patch_flat_exchange(monkeypatch)
    from research_charts.hlm_private_ws_readiness_v1 import patch_readiness
    from research_charts.hlm_worker_status_v1 import utc_now

    _ws_now = utc_now()
    patch_readiness(
        {
            "connected": True,
            "authenticated": True,
            "position_subscribed": True,
            "order_subscribed": True,
            "execution_fast_subscribed": True,
            "execution_full_subscribed": True,
            "heartbeat_ok": True,
            "exchange_synced": True,
            "sync_conflict": False,
            "message_queue_overflow_unresolved": False,
            "last_ping_at": _ws_now,
            "last_pong_at": _ws_now,
            "connection_epoch": 1,
            "heartbeat_evidence_epoch": 1,
            "overall": "READY",
        }
    )
    yield {"layout": layout, "ws": ws}
    clear_recovery_cooldown_for_tests()


def test_tg5_accounting_recovery_pending_blocks_second_start_zero_entry_submissions(tg5_e2e_env, monkeypatch):
    """Snapshot may be cleared while ledger recovery is incomplete; START must not submit entry."""
    layout = tg5_e2e_env["layout"]
    om = _flat_recovery_om()
    _patch_session_start(monkeypatch, om, layout)
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")

    engine = _seed_worker_500_125()
    st = engine.ensure_setup(_SYM, _BASE)
    sess = _tg5_exchange_flat_session()
    _terminalize_owned_orders(sess)
    save_real_session(sess, root=layout["real_exec"])

    rec = _reconcile_exchange_flat(sess=sess, om=om, worker_state=st)
    assert rec.get("released") is True, rec
    assert rec.get("accounting_recovery_pending") is True
    assert sess.get("entry_submit_status") == FLAT_ACCOUNTING_RECOVERY_PENDING_STATUS
    assert "confirmed_position_snapshot" not in sess
    assert st.accounting.long_qty == Decimal(_LONG_QTY)
    assert st.accounting.short_qty == Decimal(_HEDGE_QTY)
    save_real_session(sess, root=layout["real_exec"])

    preview = {
        "symbol": _SYM,
        "live_setup_id": _SID,
        "revision": 1,
        "trade_generation": _TG,
        "strategy": {"planned_long_qty": _LONG_QTY, "entry_type": "Market"},
        "action_lines": [{"live_line_ref": "live-entry", "hedge_action": "main_long_open"}],
        "readiness": {"variant": "A", "long_size": "0", "short_size": "0"},
        "sync_state": {"status": "SYNCED"},
        "exchange_snapshot_ref": {
            "variant": "A",
            "long_qty": "0",
            "short_qty": "0",
            "open_orders": [],
        },
    }
    save_preview(preview, root=layout["preview"])
    posts_before = len(om.posts)

    real = HlmLiveRealSession.open(_SYM, _SID, preview_root=layout["preview"])
    real.executor = HlmLiveRealExecutor(order_manager=om)
    real.preview = preview
    out2 = real.execute_start(body={"user_confirmed_real_start": True})
    entry_posts = [
        b for p, b in om.posts[posts_before:] if p.endswith("/order/create") and str(b.get("side")) == "Buy"
    ]
    assert out2.get("blocked") is True
    assert out2.get("reason") == "accounting_recovery_pending"
    assert out2.get("actual_exchange_writes", 0) == 0
    assert len(entry_posts) == 0


def test_tg5_complete_lifecycle_safe_reset_and_second_real_start_market_entry(tg5_e2e_env, monkeypatch, tmp_path):
    layout = tg5_e2e_env["layout"]
    ws = tg5_e2e_env["ws"]
    om = _flat_recovery_om()
    ex = _patch_session_start(monkeypatch, om, layout)
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setattr(
        "research_charts.hlm_safe_reset_setup_v1._archive_dir",
        lambda: tmp_path / "arch",
    )

    engine = _seed_worker_500_125()
    st = engine.ensure_setup(_SYM, _BASE)
    sess = _tg5_exchange_flat_session()
    _terminalize_owned_orders(sess)
    save_real_session(sess, root=layout["real_exec"])

    rec = _reconcile_exchange_flat(sess=sess, om=om, worker_state=st)
    assert rec.get("accounting_recovery_pending") is True
    assert "confirmed_position_snapshot" not in sess
    assert st.accounting.long_qty == Decimal(_LONG_QTY) and st.accounting.short_qty == Decimal(_HEDGE_QTY)

    pending_acct = (sess.get("accounting_recovery_pending") or {}).get("worker_accounting_at_pending") or {}
    assert pending_acct.get("long_qty") in ("500", 500)
    assert pending_acct.get("short_qty") in ("250", 250, "125", 125)

    st_reload = engine.ensure_setup(_SYM, _BASE)
    partial_fill = HlmSetupFill(
        hedge_setup_id=_BASE,
        symbol=_SYM,
        execution_id="tg5-partial-tp",
        order_id=_TP_OID,
        order_link_id=setup_order_link_id(_BASE, "hedge-close-25", generation=_ENTRY_GEN),
        timestamp="2026-12-17T12:59:00Z",
        side="Buy",
        position_idx=2,
        action=HEDGE_CLOSE_25,
        qty=Decimal(_PARTIAL_CLOSE),
        fill_price=Decimal("0.04767"),
        fee=Decimal("0.01"),
        fee_currency="USDT",
        data_source="WORKER",
    )
    seen_ids = {f.execution_id for f in st_reload.fills}
    apply_fill(st_reload.accounting, partial_fill, seen=seen_ids)
    st_reload.fills.append(partial_fill)
    assert st_reload.accounting.long_qty == Decimal(_LONG_QTY)
    assert st_reload.accounting.short_qty == Decimal(_SHORT_AFTER_TP)
    engine._persist_fills(st_reload)

    _attach_recovery_executions(om)
    sess = load_real_session(_SYM, _SID, root=layout["real_exec"]) or sess
    _attach_external_close_attributions(sess)
    save_real_session(sess, root=layout["real_exec"])
    fin = maybe_finalize_flat_accounting_recovery_at_worker_tick(
        symbol=_SYM,
        live_setup_id=_SID,
        executor=HlmLiveRealExecutor(order_manager=om),
        session_doc=sess,
    )
    assert fin and fin.get("finalized"), fin
    sess = load_real_session(_SYM, _SID, root=layout["real_exec"]) or {}
    assert sess.get("entry_submit_status") == FLAT_RECONCILE_STATUS
    assert int(sess["trade_generation"]) == _TG + 1
    assert "confirmed_position_snapshot" not in sess
    reset_out = safe_reset_setup(ws, {"symbol": _SYM, "confirm": True, "planned_long_qty": _LONG_QTY})
    assert reset_out.get("ok") is True
    _seed_draft_hedge_lines(ws)
    live_prepare(ws, {"symbol": _SYM, "planned_long_qty": _LONG_QTY, "entry_type": "Market"})
    preview = load_preview(_SYM, _SID, root=layout["preview"])
    assert preview is not None
    from research_charts.hlm_hedge_service_v1 import list_hedge_lines

    assert len(list_hedge_lines(ws, symbol=_SYM)) >= 1
    preview["sync_state"] = {"status": "SYNCED"}
    preview["exchange_snapshot_ref"] = {
        "variant": "A",
        "long_qty": "0",
        "short_qty": "0",
        "open_orders": [],
        "last_price": "0.04790",
        "mark_price": "0.04790",
    }
    save_preview(preview, root=layout["preview"])
    live_reprepare_orders(
        {
            "symbol": _SYM,
            "readiness_variant": "A",
            "exchange_snapshot": {
                "variant": "A",
                "long_qty": "0",
                "short_qty": "0",
                "open_orders": [],
                "last_price": "0.04790",
                "mark_price": "0.04790",
            },
        }
    )

    posts_before = len(om.posts)
    real = HlmLiveRealSession.open(_SYM, _SID, preview_root=layout["preview"])
    real.executor = ex
    preview = load_preview(_SYM, _SID, root=layout["preview"]) or preview
    real.preview = preview
    start_out = real.execute_start(
        body={
            "user_confirmed_real_start": True,
            "user_confirmed_entry_only_no_hedge": True,
            "readiness_variant": "A",
            "exchange_snapshot": {
                "variant": "A",
                "long_qty": "0",
                "short_qty": "0",
                "open_orders": [],
                "last_price": "0.04790",
                "mark_price": "0.04790",
            },
        }
    )
    assert start_out.get("blocked") is not True, (start_out.get("reason"), start_out.get("stage"), start_out)
    entry_posts = [
        b for p, b in om.posts[posts_before:] if p.endswith("/order/create") and str(b.get("side")) == "Buy"
    ]
    assert len(entry_posts) >= 1, om.posts[posts_before:]
    assert start_out.get("actual_exchange_writes", 0) >= 1

    sess_after = load_real_session(_SYM, _SID, root=layout["real_exec"]) or {}
    assert sess_after.get("entry_submit_status") in ("ORDER_CONFIRMED", "EXCHANGE_ACCEPTED", "SUBMIT_PENDING")
    chart_hedge_open = [
        ln
        for ln in list_hedge_lines(ws, symbol=_SYM)
        if (ln.get("hedge_action") or ln.get("metadata", {}).get("hedge_action")) == "hedge_open_50"
    ]
    assert chart_hedge_open, list_hedge_lines(ws, symbol=_SYM)