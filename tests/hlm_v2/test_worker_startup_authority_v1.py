"""Startup authority: fresh REST + durable persist before dependent economics."""

from __future__ import annotations

import json
import os
import threading
from collections import deque
from decimal import Decimal
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from hlm.persistence.session_patch import SESSION_PATCH_UNSET

_SYM = "DOGEUSDT"
_SID = "hlm-doge-startup-live"
_BASE = _SID.replace("-live", "")


def _confirmed_disk_session() -> dict:
    return {
        "real_session_active": True,
        "symbol": _SYM,
        "live_setup_id": _SID,
        "trade_generation": 2,
        "state_revision": 5,
        "entry_submit_status": "ORDER_CONFIRMED",
        "entry_adopted": True,
        "order_map": {},
        "position_authority": {"freshness": "fresh", "current_long_qty": "200"},
        "confirmed_position_snapshot": {
            "schema": "hlm_confirmed_position_snapshot_v1",
            "status": "confirmed",
            "trade_generation": 2,
            "long_qty": "200",
            "short_qty": "0",
            "ledger_revision": "rev-durable",
            "rest_confirmation_seq": 2,
            "reconciliation_blockers": [],
        },
    }


def _persist_allow_tail_only(disk_session: dict):
    def _fn(*a, **k):
        from hlm.persistence.session_revision import RealSessionPersistError

        patch = a[2] if len(a) >= 3 else {}
        if not isinstance(patch, dict):
            raise RealSessionPersistError("disk fail")
        if "confirmed_position_snapshot" in patch or patch is k.get("patch"):
            if isinstance(k.get("patch"), dict) and "confirmed_position_snapshot" in k.get("patch", {}):
                raise RealSessionPersistError("disk fail")
        if "confirmed_position_snapshot" in patch or "position_authority" in patch:
            raise RealSessionPersistError("disk fail")
        if patch == k and not isinstance(patch, dict):
            pass
        # full session persist
        if isinstance(patch, dict) and "symbol" in patch and "live_setup_id" in patch:
            raise RealSessionPersistError("disk fail")
        return disk_session

    return _fn


def _accounting() -> object:
    from research_charts.hlm_setup_ledger_v1 import HlmAccountingState

    return HlmAccountingState(
        hedge_setup_id=_BASE,
        symbol=_SYM,
        original_main_position_qty=None,
        long_qty=Decimal("200"),
        long_avg=None,
        short_qty=Decimal("0"),
        short_avg=None,
        realized_gross_pnl=Decimal("0"),
        fees_paid=Decimal("0"),
        funding_net=Decimal("0"),
        fill_count=0,
        ledger_revision="rev-durable",
        data_source="worker_test",
        accounting_status="ok",
    )


@pytest.fixture
def startup_env(tmp_path, monkeypatch):
    from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation

    apply_hlm_test_isolation(monkeypatch, tmp_path)
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_LIVE_MOCK_EXECUTION", "1")
    from hlm.positions.confirmed_runtime import clear_position_authority_store

    from research_charts.hlm_live_real_worker_bridge_v1 import (
        _STARTUP_AUTHORITY_GENERATIONS,
    )

    clear_position_authority_store()
    _STARTUP_AUTHORITY_GENERATIONS.clear()
    try:
        yield tmp_path
    finally:
        _STARTUP_AUTHORITY_GENERATIONS.clear()
        clear_position_authority_store()


def _wire_tick_mocks(monkeypatch, *, disk_session: dict, engine, st, p1hfg_calls: list) -> MagicMock:
    monkeypatch.setattr(
        "research_charts.hlm_live_real_worker_bridge_v1.real_session_active",
        lambda sym, sid: True,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_real_worker_bridge_v1.load_real_session",
        lambda sym, sid: dict(disk_session),
    )
    monkeypatch.setattr(
        "research_charts.hlm_worker_engine_v1.registry_snapshot",
        lambda: {"symbol_setups": {_SYM: _BASE}},
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_real_worker_bridge_v1.get_engine",
        lambda **kw: engine,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_real_worker_bridge_v1._message_queue",
        lambda: deque(),
    )
    monkeypatch.setattr(
        "research_charts.hlm_worker_engine_v1.ensure_worker_accounting_matches_session",
        lambda *a, **k: None,
    )
    monkeypatch.setattr(
        "research_charts.hlm_worker_engine_v1.maybe_correct_phantom_worker_short",
        lambda *a, **k: None,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_flat_position_reconcile_v1.maybe_flat_reconcile_at_worker_tick",
        lambda **kw: None,
    )
    monkeypatch.setattr(
        "research_charts.hlm_hedge_execution_v1.process_p1hfg_tick",
        lambda **kw: (p1hfg_calls.append(1) or {"ok": True}),
    )
    from tests.hlm_v2._worker_preview_mock_v1 import worker_tick_preview_loader

    monkeypatch.setattr(
        "research_charts.hlm_live_store_v1.load_preview",
        worker_tick_preview_loader(symbol=_SYM, live_setup_id=_SID),
    )
    monkeypatch.setattr(
        "research_charts.hlm_position_authority_integration_v1.resolve_trade_generation_for_live_setup",
        lambda **kw: 2,
    )
    monkeypatch.setattr(
        "research_charts.hlm_hedge_execution_gate_v1.hedge_execution_writes_allowed",
        lambda: True,
    )
    fake_sess = MagicMock(
        executor=MagicMock(reconcile_positions=lambda **k: {"ok": True, "positions": []}),
        submit_line_order=MagicMock(return_value={"ok": True, "actual_exchange_writes": 0}),
    )
    monkeypatch.setattr("research_charts.hlm_live_real_session_v1.HlmLiveRealSession.open", lambda *a, **k: fake_sess)
    monkeypatch.setattr(
        "research_charts.hlm_worker_execution_fault_v1.clear_worker_execution_fault",
        lambda **kw: None,
    )
    return fake_sess


def test_catastrophic_restart_blocks_until_rest_durable_persist(startup_env, monkeypatch) -> None:
    from research_charts.hlm_live_real_worker_bridge_v1 import process_real_worker_tick
    from research_charts.hlm_reconciliation_runtime_shim_v1 import _wire_reconciliation_runtime_ports
    from research_charts.hlm_worker_engine_v1 import HlmWorkerEngine

    _wire_reconciliation_runtime_ports()
    monkeypatch.setattr(
        "research_charts.hlm_live_full_trade_closure_v1.process_full_trade_be_closure_tick",
        lambda **kw: {"skipped": True},
    )
    disk_session = _confirmed_disk_session()
    p1hfg_calls: list[int] = []

    persist_fail = _persist_allow_tail_only(disk_session)

    monkeypatch.setattr(
        "hlm.reconciliation.position_authority_integration.persist_authoritative_position_authority",
        lambda **kw: (_ for _ in ()).throw(__import__("hlm.persistence.session_revision", fromlist=["RealSessionPersistError"]).RealSessionPersistError("disk fail")),
    )
    monkeypatch.setattr(
        "research_charts.hlm_position_authority_integration_v1.persist_authoritative_position_authority",
        lambda **kw: (_ for _ in ()).throw(__import__("hlm.persistence.session_revision", fromlist=["RealSessionPersistError"]).RealSessionPersistError("disk fail")),
    )

    def _mutate_fail(sym, sid, mutator, **kw):
        from hlm.persistence.session_revision import RealSessionPersistError

        raise RealSessionPersistError("mutate fail")

    monkeypatch.setattr("research_charts.hlm_live_real_store_v1.mutate_real_session", _mutate_fail)
    monkeypatch.setattr("research_charts.hlm_live_real_worker_bridge_v1.persist_real_session_patch", _persist_allow_tail_only(disk_session))
    monkeypatch.setattr(
        "research_charts.hlm_worker_execution_fault_v1.unresolved_pa_persist_fault_for_setup",
        lambda **kw: {"stage": "position_authority_persist_durable_block", "live_setup_id": _SID, "trade_generation": 2},
    )
    monkeypatch.setattr("research_charts.hlm_worker_execution_fault_v1.record_worker_execution_fault", lambda **kw: None)

    engine = HlmWorkerEngine()
    st = engine.ensure_setup(_SYM, _BASE)
    st.accounting = _accounting()
    assert st.startup_authority_established_generation is None

    fake_sess = _wire_tick_mocks(monkeypatch, disk_session=disk_session, engine=engine, st=st, p1hfg_calls=p1hfg_calls)

    rest_attempts: list[int] = []

    def _reconcile(**kw):
        rest_attempts.append(1)
        if kw.get("block_snapshot_current"):
            return {"ok": True, "skipped": False, "confirmed": False, "actual_exchange_writes": 0}
        return {"ok": True, "skipped": True, "reason": "snapshot_current", "actual_exchange_writes": 0}

    monkeypatch.setattr(
        "research_charts.hlm_central_post_fill_reconcile_v1.reconcile_after_worker_fills",
        _reconcile,
    )

    out1 = process_real_worker_tick(
        symbol=_SYM,
        live_setup_id=_SID,
        setup_id=_BASE,
        executor=fake_sess.executor,
        observe_only=False,
        open_orders=[],
    )
    assert out1.get("position_reconciliation_blocked") is True
    assert not p1hfg_calls
    assert not st.has_startup_authority(2)

    def _reconcile_ok(**kw):
        sess = kw["session_doc"]
        sess["confirmed_position_snapshot"] = {
            **_confirmed_disk_session()["confirmed_position_snapshot"],
            "rest_confirmation_seq": 5,
        }
        return {"ok": True, "skipped": False, "confirmed": True, "actual_exchange_writes": 0}

    persist_calls: list[int] = []

    def _persist_ok(*a, **k):
        persist_calls.append(1)
        disk_session.update(k.get("patch", k[2] if len(a) > 2 else {})) if False else None
        return disk_session

    monkeypatch.setattr(
        "research_charts.hlm_central_post_fill_reconcile_v1.reconcile_after_worker_fills",
        _reconcile_ok,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_real_worker_bridge_v1.persist_real_session_patch",
        lambda *a, **k: (persist_calls.append(1) or disk_session),
    )
    monkeypatch.setattr(
        "research_charts.hlm_worker_execution_fault_v1.unresolved_pa_persist_fault_for_setup",
        lambda **kw: None,
    )

    out2 = process_real_worker_tick(
        symbol=_SYM,
        live_setup_id=_SID,
        setup_id=_BASE,
        executor=fake_sess.executor,
        observe_only=False,
        open_orders=[],
    )
    assert persist_calls
    assert st.has_startup_authority(2)
    assert not out2.get("position_reconciliation_blocked")
    assert p1hfg_calls


def test_healthy_startup_rest_then_snapshot_current(startup_env, monkeypatch) -> None:
    from research_charts import hlm_central_post_fill_reconcile_v1 as pfr
    from research_charts.hlm_live_real_worker_bridge_v1 import process_real_worker_tick
    from research_charts.hlm_reconciliation_runtime_shim_v1 import _wire_reconciliation_runtime_ports
    from research_charts.hlm_worker_engine_v1 import HlmWorkerEngine

    _wire_reconciliation_runtime_ports()
    monkeypatch.setattr(
        "research_charts.hlm_live_full_trade_closure_v1.process_full_trade_be_closure_tick",
        lambda **kw: {"skipped": True},
    )
    disk_session = _confirmed_disk_session()
    p1hfg_calls: list[int] = []
    reconcile_meta: list[dict] = []

    def _wrap(**kw):
        block = bool(kw.get("block_snapshot_current"))
        reconcile_meta.append({"block": block, "reason": None})
        if block:
            snap = dict((_confirmed_disk_session()["confirmed_position_snapshot"]))
            snap["rest_confirmation_seq"] = int(snap.get("rest_confirmation_seq") or 0) + 1
            kw["session_doc"]["confirmed_position_snapshot"] = snap
            out = {"ok": True, "skipped": False, "confirmed": True, "actual_exchange_writes": 0}
        else:
            out = {"ok": True, "skipped": True, "reason": "snapshot_current", "actual_exchange_writes": 0}
        reconcile_meta[-1]["reason"] = out.get("reason")
        return out

    monkeypatch.setattr(pfr, "reconcile_after_worker_fills", _wrap)
    monkeypatch.setattr(
        "research_charts.hlm_live_real_worker_bridge_v1.persist_real_session_patch",
        lambda *a, **k: disk_session,
    )

    engine = HlmWorkerEngine()
    st = engine.ensure_setup(_SYM, _BASE)
    st.accounting = _accounting()
    fake_sess = _wire_tick_mocks(monkeypatch, disk_session=disk_session, engine=engine, st=st, p1hfg_calls=p1hfg_calls)
    fake_sess.executor.reconcile_positions = lambda **k: {
        "ok": True,
        "positions": [{"symbol": _SYM, "side": "Buy", "size": "200", "avgPrice": "0.1"}],
        "positions_read": {"observation_timestamp": 1735689600.0, "received_timestamp": 1735689600.0},
    }

    process_real_worker_tick(
        symbol=_SYM,
        live_setup_id=_SID,
        setup_id=_BASE,
        executor=fake_sess.executor,
        observe_only=False,
        open_orders=[],
    )
    assert st.has_startup_authority(2)
    assert reconcile_meta[0]["block"] is True
    assert reconcile_meta[0]["reason"] != "snapshot_current"

    process_real_worker_tick(
        symbol=_SYM,
        live_setup_id=_SID,
        setup_id=_BASE,
        executor=fake_sess.executor,
        observe_only=False,
        open_orders=[],
    )
    assert reconcile_meta[1]["block"] is False
    assert reconcile_meta[1]["reason"] == "snapshot_current"


def test_trade_generation_change_invalidates_startup_authority() -> None:
    from research_charts.hlm_worker_engine_v1 import WorkerSetupState

    st = WorkerSetupState(setup_id="x", symbol=_SYM)
    st.mark_startup_authority_established(2)
    assert st.has_startup_authority(2)
    assert not st.has_startup_authority(3)


def test_failed_rest_reconciliation_keeps_startup_blocked(startup_env, monkeypatch) -> None:
    from research_charts.hlm_live_real_worker_bridge_v1 import process_real_worker_tick
    from research_charts.hlm_worker_engine_v1 import HlmWorkerEngine

    disk_session = _confirmed_disk_session()
    p1hfg_calls: list[int] = []
    engine = HlmWorkerEngine()
    st = engine.ensure_setup(_SYM, _BASE)
    st.accounting = _accounting()
    fake_sess = _wire_tick_mocks(monkeypatch, disk_session=disk_session, engine=engine, st=st, p1hfg_calls=p1hfg_calls)

    monkeypatch.setattr(
        "research_charts.hlm_central_post_fill_reconcile_v1.reconcile_after_worker_fills",
        lambda **kw: {"ok": False, "blocked": True, "confirmed": False, "actual_exchange_writes": 0},
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_real_worker_bridge_v1.persist_real_session_patch",
        lambda *a, **k: disk_session,
    )

    out = process_real_worker_tick(
        symbol=_SYM,
        live_setup_id=_SID,
        setup_id=_BASE,
        executor=fake_sess.executor,
        observe_only=False,
        open_orders=[],
    )
    assert out.get("position_reconciliation_blocked") is True
    assert not st.has_startup_authority(2)
    assert not p1hfg_calls


def test_rest_ok_persist_fail_keeps_startup_blocked(startup_env, monkeypatch) -> None:
    from research_charts.hlm_live_real_worker_bridge_v1 import process_real_worker_tick
    from research_charts.hlm_worker_engine_v1 import HlmWorkerEngine

    monkeypatch.setattr(
        "research_charts.hlm_live_full_trade_closure_v1.process_full_trade_be_closure_tick",
        lambda **kw: {"skipped": True},
    )
    disk_session = _confirmed_disk_session()
    p1hfg_calls: list[int] = []
    engine = HlmWorkerEngine()
    st = engine.ensure_setup(_SYM, _BASE)
    st.accounting = _accounting()
    fake_sess = _wire_tick_mocks(monkeypatch, disk_session=disk_session, engine=engine, st=st, p1hfg_calls=p1hfg_calls)

    def _reconcile_confirmed(**kw):
        doc = kw["session_doc"]
        snap = dict(doc["confirmed_position_snapshot"])
        snap["rest_confirmation_seq"] += 1
        doc["confirmed_position_snapshot"] = snap
        return {
            "ok": True,
            "skipped": False,
            "confirmed": True,
            "confirmed_position_snapshot": snap,
            "actual_exchange_writes": 0,
        }

    monkeypatch.setattr(
        "research_charts.hlm_central_post_fill_reconcile_v1.reconcile_after_worker_fills",
        _reconcile_confirmed,
    )

    def _persist_fail(*a, **k):
        from hlm.persistence.session_revision import RealSessionPersistError

        raise RealSessionPersistError("fail")

    monkeypatch.setattr("research_charts.hlm_live_real_worker_bridge_v1.persist_real_session_patch", _persist_allow_tail_only(disk_session))

    out = process_real_worker_tick(
        symbol=_SYM,
        live_setup_id=_SID,
        setup_id=_BASE,
        executor=fake_sess.executor,
        observe_only=False,
        open_orders=[],
    )
    assert out.get("position_reconciliation_blocked") is True
    assert not st.has_startup_authority(2)
    assert not p1hfg_calls


def test_save_worker_status_atomic_and_lock(tmp_path, monkeypatch) -> None:
    from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
    from research_charts.hlm_worker_status_v1 import load_worker_status, save_worker_status, status_path

    apply_hlm_test_isolation(monkeypatch, tmp_path)
    path = status_path()
    save_worker_status({"setup_state": {"sid-a": {"hlm_execution_status": "a"}}})
    save_worker_status({"setup_state": {"sid-b": {"hlm_execution_status": "b"}}})
    data = json.loads(path.read_text(encoding="utf-8"))
    assert "sid-a" in data.get("setup_state", {})
    assert "sid-b" in data.get("setup_state", {})
    assert not path.with_suffix(path.suffix + ".tmp").exists()
    assert load_worker_status().get("setup_state")


def test_save_worker_status_lock_serializes_concurrent_writes(tmp_path, monkeypatch) -> None:
    from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
    from research_charts.hlm_worker_status_v1 import lock_path, save_worker_status, status_path

    apply_hlm_test_isolation(monkeypatch, tmp_path)
    monkeypatch.setenv("HLM_TEST_ISOLATION_ROOT", str(tmp_path))
    path = status_path()
    barrier = threading.Barrier(2)
    errors: list[Exception] = []

    def writer(tag: str) -> None:
        try:
            barrier.wait(timeout=2)
            save_worker_status({"setup_state": {f"sid-{tag}": {"hlm_execution_status": tag}}})
        except Exception as exc:
            errors.append(exc)

    t1 = threading.Thread(target=writer, args=("x",))
    t2 = threading.Thread(target=writer, args=("y",))
    t1.start()
    t2.start()
    t1.join()
    t2.join()
    assert not errors
    data = json.loads(path.read_text(encoding="utf-8"))
    assert "sid-x" in data.get("setup_state", {})
    assert "sid-y" in data.get("setup_state", {})
    assert lock_path().is_file()

def test_priority_hedge_dispatch_exempt_from_startup_block(startup_env, monkeypatch) -> None:
    from decimal import Decimal

    from research_charts.hlm_live_real_worker_bridge_v1 import process_real_worker_tick
    from research_charts.hlm_reconciliation_runtime_shim_v1 import _wire_reconciliation_runtime_ports
    from research_charts.hlm_worker_engine_v1 import HlmWorkerEngine

    _wire_reconciliation_runtime_ports()
    disk_session = _confirmed_disk_session()
    p1hfg_calls: list[int] = []
    engine = HlmWorkerEngine()
    st = engine.ensure_setup(_SYM, _BASE)
    assert st.startup_authority_established_generation is None

    monkeypatch.setattr(
        "research_charts.hlm_central_post_fill_reconcile_v1.reconcile_after_worker_fills",
        lambda **kw: {"ok": True, "reason": "no_ledger", "skipped": True, "actual_exchange_writes": 0},
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_real_worker_bridge_v1.persist_real_session_patch",
        lambda *a, **k: disk_session,
    )
    fake_sess = _wire_tick_mocks(monkeypatch, disk_session=disk_session, engine=engine, st=st, p1hfg_calls=p1hfg_calls)
    monkeypatch.setattr(
        "research_charts.hlm_live_full_trade_closure_v1.process_full_trade_be_closure_tick",
        lambda **kw: {"skipped": True},
    )
    monkeypatch.setattr(
        "research_charts.hlm_hedge_worker_snapshot_v1.fetch_worker_open_orders",
        lambda **kw: type("Snap", (), {"ok": True, "orders": []})(),
    )

    out = process_real_worker_tick(
        symbol=_SYM,
        live_setup_id=_SID,
        setup_id=_BASE,
        executor=fake_sess.executor,
        observe_only=False,
        open_orders=[],
        hedge_dispatch_only=True,
        confirmed_long_qty=Decimal("400"),
    )
    assert p1hfg_calls, "priority hedge should run without startup authority"
    assert not st.has_startup_authority(2)
    assert not out.get("position_reconciliation_blocked")


def test_priority_hedge_persist_fail_keeps_authority_blocked_for_normal_ticks(
    startup_env, monkeypatch
) -> None:
    """Protective priority hedge may run; general authority still needs durable REST persist."""
    from decimal import Decimal

    from research_charts import hlm_central_post_fill_reconcile_v1 as pfr
    from research_charts.hlm_live_real_worker_bridge_v1 import process_real_worker_tick
    from research_charts.hlm_reconciliation_runtime_shim_v1 import _wire_reconciliation_runtime_ports
    from research_charts.hlm_worker_engine_v1 import HlmWorkerEngine

    _wire_reconciliation_runtime_ports()
    monkeypatch.setattr(
        "research_charts.hlm_live_full_trade_closure_v1.process_full_trade_be_closure_tick",
        lambda **kw: {"skipped": True},
    )
    disk_session = _confirmed_disk_session()
    p1hfg_calls: list[int] = []
    reconcile_meta: list[dict] = []

    def _reconcile_priority(**kw):
        reconcile_meta.append({"block": bool(kw.get("block_snapshot_current")), "confirmed": True})
        doc = kw["session_doc"]
        snap = dict(doc["confirmed_position_snapshot"])
        snap["rest_confirmation_seq"] += 1
        doc["confirmed_position_snapshot"] = snap
        return {
            "ok": True,
            "skipped": False,
            "confirmed": True,
            "confirmed_position_snapshot": snap,
            "actual_exchange_writes": 0,
        }

    monkeypatch.setattr(pfr, "reconcile_after_worker_fills", _reconcile_priority)
    persist_calls: list[int] = []

    def _persist_fail_first_durable_only(*a, **k):
        from hlm.persistence.session_revision import RealSessionPersistError

        persist_calls.append(1)
        if len(persist_calls) == 1:
            raise RealSessionPersistError("durable persist fail")
        return disk_session

    monkeypatch.setattr(
        "research_charts.hlm_live_real_worker_bridge_v1.persist_real_session_patch",
        _persist_fail_first_durable_only,
    )

    engine = HlmWorkerEngine()
    st = engine.ensure_setup(_SYM, _BASE)
    fake_sess = _wire_tick_mocks(monkeypatch, disk_session=disk_session, engine=engine, st=st, p1hfg_calls=p1hfg_calls)
    monkeypatch.setattr(
        "research_charts.hlm_hedge_worker_snapshot_v1.fetch_worker_open_orders",
        lambda **kw: type("Snap", (), {"ok": True, "orders": []})(),
    )

    out_pri = process_real_worker_tick(
        symbol=_SYM,
        live_setup_id=_SID,
        setup_id=_BASE,
        executor=fake_sess.executor,
        observe_only=False,
        open_orders=[],
        hedge_dispatch_only=True,
        confirmed_long_qty=Decimal("400"),
    )
    assert p1hfg_calls, "protective priority hedge must still dispatch"
    assert not st.has_startup_authority(2), "persist failed; no general startup authority"
    assert reconcile_meta[0]["block"] is True
    assert not out_pri.get("position_reconciliation_blocked")

    p1hfg_calls.clear()
    reconcile_meta.clear()

    def _reconcile_normal(**kw):
        block = bool(kw.get("block_snapshot_current"))
        reconcile_meta.append({"block": block, "reason": None})
        if block:
            return {"ok": True, "skipped": False, "confirmed": False, "actual_exchange_writes": 0}
        return {"ok": True, "skipped": True, "reason": "snapshot_current", "actual_exchange_writes": 0}

    monkeypatch.setattr(pfr, "reconcile_after_worker_fills", _reconcile_normal)

    out_norm = process_real_worker_tick(
        symbol=_SYM,
        live_setup_id=_SID,
        setup_id=_BASE,
        executor=fake_sess.executor,
        observe_only=False,
        open_orders=[],
    )
    assert reconcile_meta[0]["block"] is True
    assert reconcile_meta[0].get("reason") != "snapshot_current"
    assert out_norm.get("position_reconciliation_blocked") is True
    assert not p1hfg_calls
    assert not st.has_startup_authority(2)

