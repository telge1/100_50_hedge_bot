"""Operator accounting completion — flat recovery + safe reset worker TG guards."""

from __future__ import annotations

import sys
from contextlib import contextmanager
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import pytest

DASHBOARD_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(DASHBOARD_ROOT))
sys.path.insert(0, str(DASHBOARD_ROOT / "research_charts" / "scripts"))
sys.path.insert(0, str(DASHBOARD_ROOT.parent / "src"))

from research_charts.hlm_flat_accounting_recovery_v1 import FLAT_ACCOUNTING_RECOVERY_PENDING_STATUS
from research_charts.hlm_hedge_schema_v1 import HlmHedgeValidationError
from research_charts.hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
from research_charts.hlm_live_flat_position_reconcile_v1 import FLAT_RECONCILE_STATUS, recover_flat_real_session_operator
from research_charts.hlm_live_real_store_v1 import load_real_session, save_real_session
from research_charts.hlm_order_authority_v1 import clear_order_authority_store
from research_charts.hlm_position_authority_v1 import clear_position_authority_store, ingest_rest_reconcile
from research_charts.hlm_safe_reset_setup_v1 import _canonical_session_retirement_at_exchange_flat, safe_reset_setup
from research_charts.hlm_setup_actions_v1 import HEDGE_OPEN_50, MAIN_LONG_OPEN
from research_charts.hlm_setup_ledger_v1 import HlmSetupFill, replay_ledger
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from research_charts.hlm_worker_engine_v1 import HlmWorkerEngine
from research_charts.hlm_worker_execution_accounting_recovery_v1 import clear_recovery_cooldown_for_tests
from research_charts.hlm_worker_external_position_closure_v1 import clear_external_closure_test_state

_SYM = "DOGEUSDT"
_LIVE = "hlm-op-acct-live"
_SETUP = "hlm-op-acct"
_TG = 40

_FLAT_SNAP = {
    "ok": True,
    "long_qty": 0.0,
    "short_qty": 0.0,
    "open_orders_total": 0,
    "entry_open_matches": 0,
    "setup_open_orders": 0,
    "positions_ok": True,
    "open_orders_ok": True,
}


def _flat_positions_bundle():
    return {
        "ok": True,
        "symbol": _SYM,
        "long": [{"symbol": _SYM, "positionIdx": 1, "size": "0"}],
        "short": [{"symbol": _SYM, "positionIdx": 2, "size": "0"}],
        "source": "bybit_position_list",
    }


def _seed_flat_pa(sess: dict) -> None:
    ingest_rest_reconcile(
        symbol=_SYM,
        live_setup_id=sess["live_setup_id"],
        trade_generation=sess["trade_generation"],
        reconcile={
            "ok": True,
            "positions": {"long": [], "short": []},
            "positions_read": {"ok": True, "transport_status": "ok", "data_validity": "valid"},
        },
    )


def _session() -> dict:
    return {
        "symbol": _SYM,
        "live_setup_id": _LIVE,
        "trade_generation": _TG,
        "real_session_active": True,
        "entry_submit_status": "ORDER_CONFIRMED",
        "order_map": {LIVE_ENTRY_REF: {"order_id": "op-entry-oid", "order_link_id": "h:op:g40"}},
        "hedge_lifecycle_p1hfg": {"hedge_state": "HEDGE_FILLED", "first_tp_done": True},
    }


def _seed_open_ledger(st: object) -> None:
    st.recorded_trade_generation = _TG
    st.fills = [
        HlmSetupFill(
            hedge_setup_id=_SETUP,
            symbol=_SYM,
            execution_id="exec-long-open",
            order_id="op-entry-oid",
            order_link_id="h:op:g40",
            timestamp="1",
            side="Buy",
            position_idx=1,
            action=MAIN_LONG_OPEN,
            qty=Decimal("500"),
            fill_price=Decimal("0.05"),
            fee=Decimal("0.01"),
            fee_currency="USDT",
            data_source="WORKER",
        ),
        HlmSetupFill(
            hedge_setup_id=_SETUP,
            symbol=_SYM,
            execution_id="exec-hedge-open",
            order_id="hedge-oid",
            order_link_id="h:op:hedge",
            timestamp="2",
            side="Sell",
            position_idx=2,
            action=HEDGE_OPEN_50,
            qty=Decimal("250"),
            fill_price=Decimal("0.051"),
            fee=Decimal("0.005"),
            fee_currency="USDT",
            data_source="WORKER",
        ),
    ]
    st.accounting = replay_ledger(st.fills, hedge_setup_id=_SETUP, symbol=_SYM, data_source="WORKER")


@pytest.fixture
def env(tmp_path, monkeypatch):
    iso = apply_hlm_test_isolation(monkeypatch, tmp_path / "iso")
    worker_dir = iso["ud"] / "hlm_worker"
    worker_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr("research_charts.hlm_worker_status_v1.worker_data_dir", lambda: worker_dir)
    monkeypatch.setenv("HLM_ALLOW_STATE_WRITES", "1")
    monkeypatch.setenv("HLM_ALLOW_ACCOUNTING_RECOVERY_TEST_OM", "1")
    from research_charts import hlm_setup_registry_v1 as reg_mod

    reg_mod._save({_SYM: _SETUP})
    clear_position_authority_store()
    clear_order_authority_store()
    clear_external_closure_test_state()
    clear_recovery_cooldown_for_tests()

    @contextmanager
    def _lock_ok(*_a, **_k):
        yield True

    monkeypatch.setattr("research_charts.hlm_live_worker_queue_v1.serialized_setup", _lock_ok)

    monkeypatch.setattr(
        "hlm.reconciliation.flat_position_lifecycle._verify_entry_generation_filled",
        lambda **_kw: {"ok": True},
    )

    yield iso
    clear_external_closure_test_state()
    clear_recovery_cooldown_for_tests()


def test_operator_flat_recovery_residual_ledger_pending(env):
    sess = _session()
    _seed_flat_pa(sess)
    exec_root = env["real_exec"]
    save_real_session(sess, root=exec_root)
    engine = HlmWorkerEngine()
    st = engine.ensure_setup(_SYM, _SETUP)
    _seed_open_ledger(st)
    engine._persist_fills(st)
    tg0 = int(sess["trade_generation"])

    out = recover_flat_real_session_operator(
        symbol=_SYM,
        live_setup_id=_LIVE,
        operator="test_operator",
        reason="residual_ledger",
        exchange_snapshot=_FLAT_SNAP,
    )
    assert out.get("accounting_recovery_pending")
    assert out.get("recovery_reason") == "residual_ledger"
    sess_after = load_real_session(_SYM, _LIVE, root=exec_root) or {}
    assert sess_after.get("entry_submit_status") == FLAT_ACCOUNTING_RECOVERY_PENDING_STATUS
    assert int(sess_after.get("trade_generation") or 0) == tg0
    engine._load_fills(st)
    assert st.accounting.long_qty == Decimal("500")
    assert len(st.fills) == 2


def test_operator_flat_recovery_generation_mismatch_blocked(env):
    sess = _session()
    sess["trade_generation"] = _TG + 1
    _seed_flat_pa(sess)
    exec_root = env["real_exec"]
    save_real_session(sess, root=exec_root)
    engine = HlmWorkerEngine()
    st = engine.ensure_setup(_SYM, _SETUP)
    _seed_open_ledger(st)
    engine._persist_fills(st)

    out = recover_flat_real_session_operator(
        symbol=_SYM,
        live_setup_id=_LIVE,
        operator="test_operator",
        reason="mismatch",
        exchange_snapshot=_FLAT_SNAP,
    )
    assert out.get("blocked") and out.get("reason") == "worker_session_trade_generation_mismatch"
    assert out.get("worker_recorded_trade_generation") == _TG
    assert out.get("session_trade_generation") == _TG + 1


def test_safe_reset_flat_reconcile_generation_mismatch_blocked(env):
    sess = _session()
    sess["trade_generation"] = _TG + 2
    exec_root = env["real_exec"]
    save_real_session(sess, root=exec_root)
    engine = HlmWorkerEngine()
    st = engine.ensure_setup(_SYM, _SETUP)
    _seed_open_ledger(st)
    engine._persist_fills(st)

    gate = {
        "ok": True,
        "symbol": _SYM,
        "long_size": "0",
        "short_size": "0",
        "open_orders_count": 0,
    }
    out = _canonical_session_retirement_at_exchange_flat(symbol=_SYM, live_setup_id=_LIVE, gate=gate)
    assert out and out.get("reason") == "worker_session_trade_generation_mismatch"


def test_safe_reset_tg_mismatch_blocks_public_reset_without_mutation(env, monkeypatch):
    from research_charts.hlm_live_store_v1 import load_preview, save_preview
    from research_charts.workspace_session import reset_workspace_for_tests

    ws = reset_workspace_for_tests()
    preview_root = env["preview"]
    preview = {
        "symbol": _SYM,
        "live_setup_id": _LIVE,
        "revision": 1,
        "action_lines": [{"hedge_action": "hedge_open_50", "exchange_status": "DRAFT"}],
    }
    save_preview(preview, root=preview_root)
    d = ws._trp["make_hline"](symbol=_SYM, price=0.05, created_on_timeframe="5m")
    ws.drawings.add_drawing(d)
    ws.persist_drawings()
    drawing_count_before = len(ws.drawings.get_drawings(_SYM, include_hidden=True))

    sess = _session()
    sess["trade_generation"] = _TG + 3
    exec_root = env["real_exec"]
    save_real_session(sess, root=exec_root)
    engine = HlmWorkerEngine()
    st = engine.ensure_setup(_SYM, _SETUP)
    _seed_open_ledger(st)
    engine._persist_fills(st)
    sess_before = load_real_session(_SYM, _LIVE, root=exec_root) or {}

    monkeypatch.setattr(
        "research_charts.hlm_safe_reset_setup_v1.assess_safe_reset_flat_gate",
        lambda **k: {
            "ok": True,
            "blockers": [],
            "long_size": "0",
            "short_size": "0",
            "open_orders_count": 0,
            "actual_exchange_writes": 0,
        },
    )
    monkeypatch.setattr("research_charts.hlm_safe_reset_setup_v1._archive_dir", lambda: env["ud"] / "arch")
    monkeypatch.setattr("research_charts.hlm_live_gate_v1.require_live_preview_enabled", lambda: None)

    with pytest.raises(HlmHedgeValidationError, match="worker_session_trade_generation_mismatch"):
        safe_reset_setup(ws, {"symbol": _SYM, "confirm": True, "live_setup_id": _LIVE})

    assert load_preview(_SYM, _LIVE, root=preview_root) is not None
    assert len(ws.drawings.get_drawings(_SYM, include_hidden=True)) == drawing_count_before
    sess_after = load_real_session(_SYM, _LIVE, root=exec_root) or {}
    assert int(sess_after.get("trade_generation") or 0) == int(sess_before.get("trade_generation") or 0)
    engine._load_fills(st)
    assert len(st.fills) == 2


def test_safe_reset_blocked_while_accounting_recovery_pending(env, monkeypatch):
    ws = SimpleNamespace(drawings=SimpleNamespace(get_drawings=lambda *_a, **_k: [], add_drawing=lambda *_a: None))
    sess = _session()
    sess["entry_submit_status"] = FLAT_ACCOUNTING_RECOVERY_PENDING_STATUS
    sess["real_session_active"] = False
    sess["accounting_recovery_pending"] = {"trade_generation": _TG}
    exec_root = env["real_exec"]
    save_real_session(sess, root=exec_root)

    monkeypatch.setattr(
        "research_charts.hlm_safe_reset_setup_v1.assess_safe_reset_flat_gate",
        lambda **k: {
            "ok": True,
            "blockers": [],
            "long_size": "0",
            "short_size": "0",
            "open_orders_count": 0,
            "actual_exchange_writes": 0,
        },
    )
    monkeypatch.setattr("research_charts.hlm_safe_reset_setup_v1._archive_dir", lambda: env["ud"] / "arch")
    monkeypatch.setattr("research_charts.hlm_live_gate_v1.require_live_preview_enabled", lambda: None)
    monkeypatch.setattr(
        "research_charts.hlm_safe_reset_setup_v1._canonical_session_retirement_at_exchange_flat",
        lambda **k: {"ok": True, "accounting_recovery_pending": True},
    )

    with pytest.raises(HlmHedgeValidationError, match="accounting_recovery_pending"):
        safe_reset_setup(ws, {"symbol": _SYM, "confirm": True, "live_setup_id": _LIVE})


def test_operator_flat_recovery_complete_ledger_permits_release(env):
    from research_charts.hlm_live_flat_position_reconcile_v1 import positions_bundle_from_exchange_quantities
    from research_charts.hlm_worker_external_position_closure_v1 import (
        EXTERNAL_CLOSURE_DATA_SOURCE,
        recover_attributed_external_position_closures,
    )

    close_oid_short = "close-short-oid"
    close_oid_long = "close-long-oid"
    close_exec_short = "close-exec-short"
    close_exec_long = "close-exec-long"
    sess = _session()
    sess["attributed_external_closures"] = [
        {
            "trade_generation": _TG,
            "order_id": close_oid_short,
            "exec_id": close_exec_short,
            "position_idx": 2,
            "classification": "external_manual_close",
        },
        {
            "trade_generation": _TG,
            "order_id": close_oid_long,
            "exec_id": close_exec_long,
            "position_idx": 1,
            "classification": "external_manual_close",
        },
    ]
    _seed_flat_pa(sess)
    exec_root = env["real_exec"]
    save_real_session(sess, root=exec_root)
    engine = HlmWorkerEngine()
    st = engine.ensure_setup(_SYM, _SETUP)
    _seed_open_ledger(st)
    engine._persist_fills(st)

    from hlm_p5_fake_exchange_v1 import P5IncidentFakeOM

    om = P5IncidentFakeOM()
    for row in (
        {
            "symbol": _SYM,
            "execId": close_exec_short,
            "orderId": close_oid_short,
            "execQty": "250",
            "execPrice": "0.049",
            "execFee": "0.006",
            "feeCurrency": "USDT",
            "side": "Buy",
            "positionIdx": 2,
        },
        {
            "symbol": _SYM,
            "execId": close_exec_long,
            "orderId": close_oid_long,
            "execQty": "500",
            "execPrice": "0.049",
            "execFee": "0.012",
            "feeCurrency": "USDT",
            "side": "Sell",
            "positionIdx": 1,
        },
    ):
        om.add_simulated_execution(row)
    ex = SimpleNamespace(_om_or_load=lambda: om)
    recover_attributed_external_position_closures(engine, st, sess, symbol=_SYM, executor=ex)
    assert st.accounting.long_qty == Decimal("0")
    assert st.accounting.short_qty == Decimal("0")
    engine._persist_fills(st)

    positions_bundle = positions_bundle_from_exchange_quantities(
        symbol=_SYM, long_qty=Decimal("0"), short_qty=Decimal("0"), ok=True
    )
    out = recover_flat_real_session_operator(
        symbol=_SYM,
        live_setup_id=_LIVE,
        operator="test_operator",
        reason="complete_ledger",
        exchange_snapshot=_FLAT_SNAP,
    )
    assert out.get("released") or out.get("entry_submit_status") == FLAT_RECONCILE_STATUS or not out.get(
        "accounting_recovery_pending"
    )
    sess_after = load_real_session(_SYM, _LIVE, root=exec_root) or {}
    assert sess_after.get("entry_submit_status") == FLAT_RECONCILE_STATUS
    assert int(sess_after.get("trade_generation") or 0) == _TG + 1
    ext = [f for f in st.fills if getattr(f, "data_source", "") == EXTERNAL_CLOSURE_DATA_SOURCE]
    assert len(ext) == 2