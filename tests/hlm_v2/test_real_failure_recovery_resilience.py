"""Milestone 2 — adversarial failure and recovery resilience (mock exchange only)."""

from __future__ import annotations

import json
from collections import deque
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from hlm.persistence.session_patch import SESSION_PATCH_UNSET
from hlm.reconciliation import post_fill_reconcile as pfr
from hlm.reconciliation.post_fill_reconcile import (
    STATUS_MISMATCH,
    _POST_FILL_REST_RETRY_DELAY_SEC,
    dependent_position_writes_blocked,
    reconcile_after_worker_fills,
    worker_position_economics_blocked,
)
from hlm.reconciliation.worker_dependent_evidence import merge_pa_persist_failure_block_onto_disk_doc

_SYM = "DOGEUSDT"
_BASE = "hlm-doge-resilience"
_SID = f"{_BASE}-live"


@pytest.fixture
def resilience_env(tmp_path, monkeypatch):
    from research_charts.hlm_execution_runtime_shim_v1 import _wire_execution_runtime_ports
    from research_charts.hlm_reconciliation_runtime_shim_v1 import _wire_reconciliation_runtime_ports
    from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
    from hlm.positions.confirmed_runtime import clear_position_authority_store
    from research_charts.hlm_live_real_worker_bridge_v1 import _STARTUP_AUTHORITY_GENERATIONS

    _STARTUP_AUTHORITY_GENERATIONS.clear()
    paths = apply_hlm_test_isolation(monkeypatch, tmp_path / "resilience")
    clear_position_authority_store()
    _wire_reconciliation_runtime_ports()
    _wire_execution_runtime_ports()
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_LIVE_MOCK_EXECUTION", "1")
    monkeypatch.setenv("HLM_DEV_MODE", "1")
    reg_path = paths["sim"] / "hlm_symbol_setups.json"
    reg_path.write_text(json.dumps({_SYM: _BASE}), encoding="utf-8")

    def _registry_snapshot() -> dict:
        return {"symbol_setups": {_SYM: _BASE}}

    monkeypatch.setattr("research_charts.hlm_worker_engine_v1.registry_snapshot", _registry_snapshot)
    monkeypatch.setattr("research_charts.hlm_setup_registry_v1.registry_snapshot", _registry_snapshot)
    yield paths
    _STARTUP_AUTHORITY_GENERATIONS.clear()
    clear_position_authority_store()


def _ledger(*, long_qty: str = "200", short_qty: str = "0", revision: str = "rev-resilience"):
    from research_charts.hlm_setup_ledger_v1 import HlmAccountingState

    return HlmAccountingState(
        hedge_setup_id=_BASE,
        symbol=_SYM,
        original_main_position_qty=None,
        long_qty=Decimal(long_qty),
        long_avg=Decimal("0.1") if Decimal(long_qty) > 0 else None,
        short_qty=Decimal(short_qty),
        short_avg=None,
        realized_gross_pnl=Decimal("0"),
        fees_paid=Decimal("0"),
        funding_net=Decimal("0"),
        fill_count=1,
        ledger_revision=revision,
        data_source="worker_test",
        accounting_status="ok",
    )


def _session(**kwargs) -> dict:
    doc = {
        "symbol": _SYM,
        "live_setup_id": _SID,
        "trade_generation": 1,
        "state_revision": 1,
        "entry_submit_status": "ORDER_CONFIRMED",
        "entry_adopted": True,
        "order_map": {},
    }
    doc.update(kwargs)
    return doc


def _executor_qty_sequence(long_qty_per_attempt: list[str], *, short_qty: str = "0") -> MagicMock:
    call = {"n": 0}

    def _reconcile_positions(**kwargs):
        idx = min(call["n"], len(long_qty_per_attempt) - 1)
        call["n"] += 1
        long_qty = long_qty_per_attempt[idx]
        sym = _SYM
        long_rows = (
            [
                {
                    "symbol": sym,
                    "positionIdx": 1,
                    "side": "Buy",
                    "size": long_qty,
                    "avgPrice": "0.1",
                }
            ]
            if Decimal(long_qty) > 0
            else []
        )
        short_rows = (
            [
                {
                    "symbol": sym,
                    "positionIdx": 2,
                    "side": "Sell",
                    "size": short_qty,
                    "avgPrice": "0.1",
                }
            ]
            if Decimal(short_qty) > 0
            else []
        )
        return {
            "ok": True,
            "positions": {"symbol": sym, "long": long_rows, "short": short_rows},
            "positions_read": {
                "observation_timestamp": 1735689600.0,
                "received_timestamp": 1735689600.0,
            },
        }

    ex = MagicMock()
    ex.reconcile_positions.side_effect = _reconcile_positions
    return ex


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


def _wire_tick_mocks(monkeypatch, *, disk_session: dict, engine, st, p1hfg_calls: list) -> MagicMock:
    monkeypatch.setattr(
        "research_charts.hlm_live_real_worker_bridge_v1.real_session_active",
        lambda sym, sid: disk_session.get("real_session_active", True),
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_real_worker_bridge_v1.load_real_session",
        lambda sym, sid: disk_session,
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
        lambda **kw: (p1hfg_calls.append(1) or {"ok": True, "actual_exchange_writes": 0}),
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_store_v1.load_preview",
        lambda *a, **k: {"action_lines": [], "strategy": {}},
    )
    monkeypatch.setattr(
        "research_charts.hlm_position_authority_integration_v1.resolve_trade_generation_for_live_setup",
        lambda **kw: disk_session.get("trade_generation", 2),
    )
    monkeypatch.setattr(
        "research_charts.hlm_hedge_execution_gate_v1.hedge_execution_writes_allowed",
        lambda: True,
    )
    monkeypatch.setattr(
        "research_charts.hlm_worker_execution_fault_v1.clear_worker_execution_fault",
        lambda **kw: None,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_full_trade_closure_v1.process_full_trade_be_closure_tick",
        lambda **kw: {"skipped": True},
    )
    fake_sess = MagicMock(
        reconcile_positions=lambda **k: {"ok": True, "positions": []},
        submit_line_order=MagicMock(return_value={"ok": True, "actual_exchange_writes": 0}),
    )
    monkeypatch.setattr("research_charts.hlm_live_real_session_v1.HlmLiveRealSession.open", lambda *a, **k: fake_sess)
    return fake_sess


@pytest.fixture
def sleep_spy(monkeypatch):
    calls: list[float] = []

    def _record(delay: float = _POST_FILL_REST_RETRY_DELAY_SEC) -> None:
        calls.append(delay)

    monkeypatch.setattr(pfr, "_sleep_retry_delay", _record)
    return calls


def test_delayed_rest_position_updates_fail_closed_until_settled(
    resilience_env, sleep_spy, monkeypatch
) -> None:
    retry_events: list[tuple[str, dict]] = []
    real_trace = pfr._trace

    def _trace(event_type: str, payload: dict, *, symbol: str | None = None) -> None:
        retry_events.append((event_type, dict(payload)))
        real_trace(event_type, payload, symbol=symbol)

    monkeypatch.setattr(pfr, "_trace", _trace)

    session = _session()
    session["confirmed_position_snapshot"] = {
        "schema": "hlm_confirmed_position_snapshot_v1",
        "status": "pending",
        "rest_confirmation_seq": 0,
        "trade_generation": 1,
    }
    prev_seq = 0

    ex = _executor_qty_sequence(["0", "0", "200"])
    out = reconcile_after_worker_fills(
        symbol=_SYM,
        live_setup_id=_SID,
        session_doc=session,
        ledger=_ledger(),
        applied_execution_ids=["exec-delayed-1"],
        executor=ex,
    )
    assert out.get("confirmed") is True
    assert ex.reconcile_positions.call_count == 3
    assert len(sleep_spy) == 2
    assert all(d == pytest.approx(_POST_FILL_REST_RETRY_DELAY_SEC) for d in sleep_spy)
    retry_reasons = [
        p.get("reason")
        for ev, p in retry_events
        if ev == "post_fill_rest_reconcile_retry"
    ]
    assert len(retry_reasons) == 2
    assert all(r == "rest_ledger_qty_mismatch" for r in retry_reasons)
    snap = session["confirmed_position_snapshot"]
    assert snap["status"] == "confirmed"
    assert int(snap["rest_confirmation_seq"]) == prev_seq + 1
    assert not dependent_position_writes_blocked(session)

    session_fail = _session()
    session_fail["confirmed_position_snapshot"] = {
        "schema": "hlm_confirmed_position_snapshot_v1",
        "status": "pending",
        "rest_confirmation_seq": 0,
        "trade_generation": 1,
    }
    ex_fail = _executor_qty_sequence(["0", "0", "0"])
    out_fail = reconcile_after_worker_fills(
        symbol=_SYM,
        live_setup_id=_SID,
        session_doc=session_fail,
        ledger=_ledger(),
        applied_execution_ids=["exec-stale-all"],
        executor=ex_fail,
    )
    assert out_fail.get("blocked") is True
    assert out_fail.get("reason") == "rest_ledger_qty_mismatch"
    assert session_fail["confirmed_position_snapshot"]["status"] == STATUS_MISMATCH
    assert "rest_ledger_qty_mismatch" in session_fail["confirmed_position_snapshot"].get(
        "reconciliation_blockers", []
    )
    assert dependent_position_writes_blocked(session_fail)
    assert session_fail.get("opening_writes_blocked") is True


def test_duplicate_and_out_of_order_websocket_events(resilience_env, monkeypatch) -> None:
    from research_charts.hlm_order_ownership_v1 import setup_order_link_id
    from research_charts.hlm_worker_engine_v1 import HlmWorkerEngine

    link = setup_order_link_id(_BASE, "hedge-open-50")
    session_doc = {
        "symbol": _SYM,
        "live_setup_id": _SID,
        "trade_generation": 1,
        "entry_order_link_generation": 1,
        "hedge_lifecycle_p1hfg": {"hedge_state": "HEDGE_PREPARED", "hedge_cum_filled_qty": "0"},
        "order_map": {
            "ll-hedge-50": {"order_id": "hedge-oid-1", "hedge_action": "hedge_open_50"},
        },
    }
    monkeypatch.setattr(
        "research_charts.hlm_live_real_store_v1.load_real_session",
        lambda sym, sid: dict(session_doc),
    )

    def _full_msg(exec_id: str, *, order: int = 1):
        return {
            "topic": "execution.linear",
            "data": [
                {
                    "symbol": _SYM,
                    "execId": exec_id,
                    "orderId": "hedge-oid-1",
                    "orderLinkId": link,
                    "side": "Sell",
                    "execQty": "100",
                    "execPrice": "0.06",
                    "execType": "Trade",
                    "execTime": str(1700000000000 + order),
                    "positionIdx": 2,
                    "execFee": "0.01",
                    "feeCurrency": "USDT",
                }
            ],
        }

    def _fast_msg(exec_id: str, *, order: int = 1):
        return {
            "topic": "execution.fast.linear",
            "data": _full_msg(exec_id, order=order)["data"],
        }

    engine = HlmWorkerEngine()
    engine._require_full = True

    rows_full_first = engine.ingest_ws_message(_full_msg("exec-dup-1", order=2))
    rows_fast_late = engine.ingest_ws_message(_fast_msg("exec-dup-1", order=1))
    rows_dup = engine.ingest_ws_message(_full_msg("exec-dup-1", order=3))

    st = engine.ensure_setup(_SYM, _BASE)
    assert st.accounting is not None
    assert st.accounting.short_qty == Decimal("100")
    assert st.accounting.fill_count == 1
    assert any(r.get("applied") == "duplicate" for r in rows_dup)
    assert rows_full_first[0].get("applied") == "applied"
    assert rows_fast_late[0].get("applied") in ("applied", "duplicate")
    assert st.dedupe_store().seen("exec-dup-1")


def test_websocket_fill_loss_with_rest_reconciliation_fallback(resilience_env, monkeypatch) -> None:
    from research_charts.hlm_live_real_worker_bridge_v1 import process_real_worker_tick
    from research_charts.hlm_worker_engine_v1 import HlmWorkerEngine

    disk_session = _session(trade_generation=2)
    disk_session["confirmed_position_snapshot"] = {
        "schema": "hlm_confirmed_position_snapshot_v1",
        "status": "stale",
        "trade_generation": 2,
        "long_qty": "0",
        "short_qty": "0",
        "ledger_revision": "rev-resilience",
        "rest_confirmation_seq": 0,
        "pending_execution_ids": ["lost-ws-exec-1"],
        "reconciliation_blockers": ["awaiting_rest"],
    }
    p1hfg_calls: list[int] = []
    engine = HlmWorkerEngine()
    st = engine.ensure_setup(_SYM, _BASE)
    st.accounting = _ledger(long_qty="200")
    fake_sess = _wire_tick_mocks(monkeypatch, disk_session=disk_session, engine=engine, st=st, p1hfg_calls=p1hfg_calls)

    reconcile_calls: list[bool] = []
    real_reconcile = pfr.reconcile_after_worker_fills

    def _reconcile_capture(**kw):
        reconcile_calls.append(bool(kw.get("block_snapshot_current")))
        return real_reconcile(**kw)

    monkeypatch.setattr(
        "research_charts.hlm_central_post_fill_reconcile_v1.reconcile_after_worker_fills",
        _reconcile_capture,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_real_worker_bridge_v1.persist_real_session_patch",
        lambda *a, **k: disk_session,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_real_worker_bridge_v1._start_ws_listener_if_needed",
        lambda: None,
    )

    fake_sess.executor = _executor_qty_sequence(["200"])

    out = process_real_worker_tick(
        symbol=_SYM,
        live_setup_id=_SID,
        setup_id=_BASE,
        executor=fake_sess.executor,
        observe_only=False,
        open_orders=[],
    )
    assert reconcile_calls, "REST reconciliation path must run without WS fills"
    post = out.get("post_fill_reconcile") or {}
    snap = disk_session.get("confirmed_position_snapshot") or {}
    assert post.get("confirmed") or snap.get("status") == "confirmed"
    assert snap.get("long_qty") == "200"
    pa = disk_session.get("position_authority") or snap.get("position_authority") or {}
    assert str(pa.get("current_long_qty") or snap.get("long_qty")) == "200"


def test_failed_session_persistence_aborts_authority_and_gates_economics(
    resilience_env, monkeypatch
) -> None:
    from research_charts.hlm_live_real_worker_bridge_v1 import process_real_worker_tick
    from research_charts.hlm_worker_engine_v1 import HlmWorkerEngine

    disk_session = _confirmed_disk_session()
    p1hfg_calls: list[int] = []
    engine = HlmWorkerEngine()
    st = engine.ensure_setup(_SYM, _BASE)
    st.accounting = _ledger(long_qty="200", revision="rev-durable")
    fake_sess = _wire_tick_mocks(monkeypatch, disk_session=disk_session, engine=engine, st=st, p1hfg_calls=p1hfg_calls)

    monkeypatch.setattr(
        "research_charts.hlm_central_post_fill_reconcile_v1.reconcile_after_worker_fills",
        lambda **kw: {
            "ok": True,
            "skipped": False,
            "confirmed": True,
            "actual_exchange_writes": 0,
        },
    )

    def _persist_fail(*a, **k):
        from hlm.persistence.session_revision import RealSessionPersistError

        raise RealSessionPersistError("post_reconcile_persist_fail")

    monkeypatch.setattr("research_charts.hlm_live_real_worker_bridge_v1.persist_real_session_patch", _persist_fail)
    monkeypatch.setattr(
        "research_charts.hlm_worker_execution_fault_v1.unresolved_pa_persist_fault_for_setup",
        lambda **kw: None,
    )

    out = process_real_worker_tick(
        symbol=_SYM,
        live_setup_id=_SID,
        setup_id=_BASE,
        executor=fake_sess.executor,
        observe_only=False,
        open_orders=[],
    )
    assert not st.has_startup_authority(2)
    assert out.get("ok") is False
    assert out.get("execution_fault") == "RealSessionPersistError"
    assert not p1hfg_calls


def test_worker_recreation_with_stale_disk_snapshot_enforces_mandatory_rest(
    resilience_env, monkeypatch
) -> None:
    from research_charts.hlm_live_real_worker_bridge_v1 import process_real_worker_tick
    from research_charts.hlm_worker_engine_v1 import HlmWorkerEngine

    disk_session = _confirmed_disk_session()
    p1hfg_calls: list[int] = []
    engine = HlmWorkerEngine()
    st = engine.ensure_setup(_SYM, _BASE)
    assert st.startup_authority_established_generation is None
    st.accounting = _ledger(long_qty="200", revision="rev-durable")
    fake_sess = _wire_tick_mocks(monkeypatch, disk_session=disk_session, engine=engine, st=st, p1hfg_calls=p1hfg_calls)

    reconcile_meta: list[dict] = []

    def _reconcile(**kw):
        block = bool(kw.get("block_snapshot_current"))
        reconcile_meta.append({"block": block})
        if block:
            return {
                "ok": True,
                "skipped": False,
                "confirmed": False,
                "actual_exchange_writes": 0,
            }
        return {
            "ok": True,
            "skipped": True,
            "reason": "snapshot_current",
            "actual_exchange_writes": 0,
        }

    monkeypatch.setattr(
        "research_charts.hlm_central_post_fill_reconcile_v1.reconcile_after_worker_fills",
        _reconcile,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_real_worker_bridge_v1.persist_real_session_patch",
        lambda *a, **k: disk_session,
    )

    rest_calls: list[int] = []
    fake_sess.executor.reconcile_positions = lambda **k: (rest_calls.append(1) or {"ok": True, "positions": []})

    out = process_real_worker_tick(
        symbol=_SYM,
        live_setup_id=_SID,
        setup_id=_BASE,
        executor=fake_sess.executor,
        observe_only=False,
        open_orders=[],
    )
    assert not st.has_startup_authority(2)
    assert reconcile_meta and reconcile_meta[0]["block"] is True
    assert out.get("position_reconciliation_blocked") is True
    assert not p1hfg_calls


def test_concurrent_session_mutation_and_generation_boundary(resilience_env) -> None:
    disk = {
        "state_revision": 9,
        "trade_generation": 2,
        "position_authority": {"freshness": "fresh", "current_long_qty": "200"},
        "confirmed_position_snapshot": {
            "status": "confirmed",
            "trade_generation": 2,
            "long_qty": "200",
            "ledger_revision": "rev-1",
            "rest_confirmation_seq": 2,
        },
    }
    session = {"trade_generation": 2}
    applied = merge_pa_persist_failure_block_onto_disk_doc(
        disk,
        session_doc=session,
        session_patch_unset=SESSION_PATCH_UNSET,
        pre_failure_baseline_revision=5,
        pre_failure_baseline_confirmation_seq=2,
    )
    assert applied is True
    assert disk["confirmed_position_snapshot"]["status"] == "stale"

    disk_skip = {
        "state_revision": 7,
        "trade_generation": 2,
        "position_authority": {"freshness": "fresh", "current_long_qty": "250"},
        "confirmed_position_snapshot": {
            "status": "confirmed",
            "trade_generation": 2,
            "long_qty": "250",
            "rest_confirmation_seq": 4,
        },
    }
    assert (
        merge_pa_persist_failure_block_onto_disk_doc(
            disk_skip,
            session_doc=session,
            session_patch_unset=SESSION_PATCH_UNSET,
            pre_failure_baseline_revision=5,
            pre_failure_baseline_confirmation_seq=2,
        )
        is False
    )

    from research_charts.hlm_worker_engine_v1 import WorkerSetupState

    st = WorkerSetupState(setup_id=_BASE, symbol=_SYM)
    st.mark_startup_authority_established(2)
    assert st.has_startup_authority(2)
    assert not st.has_startup_authority(3)


def test_protective_priority_hedge_dispatches_under_stale_position_snapshot(
    resilience_env, monkeypatch
) -> None:
    from research_charts.hlm_live_real_worker_bridge_v1 import process_real_worker_tick
    from research_charts.hlm_worker_engine_v1 import HlmWorkerEngine

    disk_session = _confirmed_disk_session()
    p1hfg_calls: list[int] = []
    engine = HlmWorkerEngine()
    st = engine.ensure_setup(_SYM, _BASE)
    assert st.startup_authority_established_generation is None
    fake_sess = _wire_tick_mocks(monkeypatch, disk_session=disk_session, engine=engine, st=st, p1hfg_calls=p1hfg_calls)

    monkeypatch.setattr(
        "research_charts.hlm_central_post_fill_reconcile_v1.reconcile_after_worker_fills",
        lambda **kw: {"ok": True, "reason": "no_ledger", "skipped": True, "actual_exchange_writes": 0},
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_real_worker_bridge_v1.persist_real_session_patch",
        lambda *a, **k: disk_session,
    )
    monkeypatch.setattr(
        "research_charts.hlm_hedge_worker_snapshot_v1.fetch_worker_open_orders",
        lambda **kw: SimpleNamespace(ok=True, orders=[]),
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
    assert p1hfg_calls, "priority protective hedge must dispatch without startup authority"
    assert not st.has_startup_authority(2)
    assert not out.get("position_reconciliation_blocked")


def test_shutdown_and_stop_behavior_leaves_clean_state(resilience_env, monkeypatch) -> None:
    from research_charts.hlm_live_real_worker_bridge_v1 import process_real_worker_tick
    from research_charts.hlm_worker_engine_v1 import HlmWorkerEngine

    disk_session = _confirmed_disk_session()
    p1hfg_calls: list[int] = []
    engine = HlmWorkerEngine()
    st = engine.ensure_setup(_SYM, _BASE)
    st.accounting = _ledger(long_qty="0", revision="rev-flat")
    st.mark_startup_authority_established(2)
    fake_sess = _wire_tick_mocks(monkeypatch, disk_session=disk_session, engine=engine, st=st, p1hfg_calls=p1hfg_calls)
    monkeypatch.setattr(
        "research_charts.hlm_live_real_worker_bridge_v1._start_ws_listener_if_needed",
        lambda: None,
    )

    disk_session["real_session_active"] = False
    monkeypatch.setattr(
        "research_charts.hlm_live_real_worker_bridge_v1.real_session_active",
        lambda sym, sid: False,
    )

    out_stopped = process_real_worker_tick(
        symbol=_SYM,
        live_setup_id=_SID,
        setup_id=_BASE,
        executor=fake_sess.executor,
        observe_only=False,
        open_orders=[],
    )
    assert out_stopped.get("reason") == "no_real_session"
    assert not p1hfg_calls

    retired = engine.retire_setup_trade_state(
        st,
        trade_generation=2,
        reason="resilience_test_retire",
    )
    assert retired.get("ok") is True
    assert st.accounting is None or st.accounting.long_qty == Decimal("0")


def test_clean_start_retires_stale_ledger_and_advances_generation(resilience_env, monkeypatch) -> None:
    """Flat exchange + stale ledger (gen 25, fills) must retire and bump session to gen 26."""
    from research_charts.hlm_worker_engine_v1 import HlmWorkerEngine, synchronize_worker_trade_generation_for_new_entry

    paths = resilience_env
    worker_dir = paths["ud"] / "hlm_worker"
    worker_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr("research_charts.hlm_worker_status_v1.worker_data_dir", lambda: worker_dir)
    monkeypatch.setattr("research_charts.hlm_worker_engine_v1.save_worker_status", lambda *a, **k: None)

    ledger_path = worker_dir / f"ledger_{_BASE}.json"
    ledger_path.write_text(
        json.dumps(
            {
                "setup_id": _BASE,
                "symbol": _SYM,
                "trade_generation": 25,
                "fills": [
                    {
                        "execution_id": "exec-tg25-hist",
                        "order_link_id": f"{_BASE}|live-entry|tg25",
                        "action": "MAIN_LONG_OPEN",
                        "side": "Buy",
                        "positionIdx": 1,
                        "qty": "400",
                        "fill_price": "0.12",
                        "timestamp": "2026-12-15T15:00:00Z",
                        "data_source": "WORKER",
                    }
                ],
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    sess = _session(trade_generation=1, real_session_active=False, entry_submit_status="")
    executor = _executor_qty_sequence(["0"], short_qty="0")
    sync = synchronize_worker_trade_generation_for_new_entry(
        sess,
        symbol=_SYM,
        live_setup_id=_SID,
        executor=executor,
    )
    assert sync.get("ok") is True
    assert sync.get("retired") is True
    assert sync.get("trade_generation") == 26
    assert sess["trade_generation"] == 26

    engine = HlmWorkerEngine()
    engine._require_full = True
    st = engine.ensure_setup(_SYM, _BASE)
    engine._load_fills(st)
    assert st.recorded_trade_generation == 26
    assert not st.fills


def test_pre_entry_sync_persists_advanced_trade_generation_to_session(resilience_env, monkeypatch) -> None:
    """Worker retire/advance must durable-write session trade_generation before REAL entry."""
    from research_charts.hlm_live_real_store_v1 import load_real_session, save_real_session
    from research_charts.hlm_worker_engine_v1 import (
        HlmWorkerEngine,
        reconcile_stale_worker_accounting_before_new_entry,
    )

    paths = resilience_env
    worker_dir = paths["ud"] / "hlm_worker"
    worker_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr("research_charts.hlm_worker_status_v1.worker_data_dir", lambda: worker_dir)
    monkeypatch.setattr("research_charts.hlm_worker_engine_v1.save_worker_status", lambda *a, **k: None)

    ledger_path = worker_dir / f"ledger_{_BASE}.json"
    ledger_path.write_text(
        json.dumps(
            {
                "setup_id": _BASE,
                "symbol": _SYM,
                "trade_generation": 25,
                "fills": [
                    {
                        "execution_id": "exec-hist-25",
                        "order_link_id": f"{_BASE}|live-entry|tg25",
                        "action": "MAIN_LONG_OPEN",
                        "side": "Buy",
                        "positionIdx": 1,
                        "qty": "500",
                        "fill_price": "0.12",
                        "timestamp": "2026-12-15T15:00:00Z",
                        "data_source": "WORKER",
                    }
                ],
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    flat = _session(trade_generation=1, real_session_active=False, entry_submit_status="ENTRY_POSITION_FLAT_RECONCILED")
    save_real_session(flat, root=paths["real_exec"])

    recon = reconcile_stale_worker_accounting_before_new_entry(
        flat,
        symbol=_SYM,
        live_setup_id=_SID,
        long_qty=Decimal("0"),
        short_qty=Decimal("0"),
        open_orders=[],
        executor=_executor_qty_sequence(["0"]),
    )
    assert recon.get("ok") is True
    assert recon.get("trade_generation") == 26

    on_disk = load_real_session(_SYM, _SID, root=paths["real_exec"]) or {}
    assert int(on_disk.get("trade_generation") or 0) == 26

    engine = HlmWorkerEngine()
    engine._require_full = True
    st = engine.ensure_setup(_SYM, _BASE)
    assert st.recorded_trade_generation == 26
    assert st.accounting.long_qty == Decimal("0")


def test_session_trade_generation_lag_healed_before_current_fill_applies(resilience_env, monkeypatch) -> None:
    """Reproduce stale_trade_generation when worker advanced but session doc lagged on disk."""
    from research_charts.hlm_live_real_store_v1 import load_real_session, save_real_session
    from research_charts.hlm_order_ownership_v1 import setup_order_link_id
    from research_charts.hlm_worker_engine_v1 import HlmWorkerEngine

    paths = resilience_env
    worker_dir = paths["ud"] / "hlm_worker"
    worker_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr("research_charts.hlm_worker_status_v1.worker_data_dir", lambda: worker_dir)
    monkeypatch.setattr("research_charts.hlm_worker_engine_v1.save_worker_status", lambda *a, **k: None)

    worker_dir.joinpath(f"ledger_{_BASE}.json").write_text(
        json.dumps(
            {
                "setup_id": _BASE,
                "symbol": _SYM,
                "trade_generation": 26,
                "fills": [],
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    lagged = _session(
        trade_generation=1,
        real_session_active=True,
        entry_submit_status="ORDER_CONFIRMED",
        entry_order_link_generation=50,
    )
    lagged["order_map"] = {"live-entry": {"order_id": "entry-oid", "order_link_id": setup_order_link_id(_BASE, "live-entry", generation=50)}}
    save_real_session(lagged, root=paths["real_exec"])

    entry_link = setup_order_link_id(_BASE, "live-entry", generation=50)
    engine = HlmWorkerEngine()
    engine._require_full = True
    rows = engine.ingest_ws_message(
        {
            "topic": "execution.linear",
            "data": [
                {
                    "symbol": _SYM,
                    "execId": "exec-entry-26",
                    "orderId": "entry-oid",
                    "orderLinkId": entry_link,
                    "side": "Buy",
                    "execQty": "500",
                    "execPrice": "0.12",
                    "execType": "Trade",
                    "execTime": "1700000000001",
                    "positionIdx": 1,
                    "execFee": "0.01",
                    "feeCurrency": "USDT",
                }
            ],
        }
    )
    assert rows[0].get("applied") == "applied"
    healed = load_real_session(_SYM, _SID, root=paths["real_exec"]) or {}
    assert int(healed.get("trade_generation") or 0) == 26
    st = engine.ensure_setup(_SYM, _BASE)
    assert st.accounting.long_qty == Decimal("500")


def test_prior_trade_generation_fill_still_rejected_after_aligned_sync(resilience_env, monkeypatch) -> None:
    from research_charts.hlm_live_real_store_v1 import save_real_session
    from research_charts.hlm_order_ownership_v1 import setup_order_link_id
    from research_charts.hlm_worker_engine_v1 import HlmWorkerEngine

    paths = resilience_env
    worker_dir = paths["ud"] / "hlm_worker"
    worker_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr("research_charts.hlm_worker_status_v1.worker_data_dir", lambda: worker_dir)
    worker_dir.joinpath(f"ledger_{_BASE}.json").write_text(
        json.dumps({"setup_id": _BASE, "symbol": _SYM, "trade_generation": 26, "fills": []}),
        encoding="utf-8",
    )
    sess = _session(trade_generation=26, real_session_active=True, entry_submit_status="ORDER_CONFIRMED")
    save_real_session(sess, root=paths["real_exec"])

    stale_link = setup_order_link_id(_BASE, "live-entry", generation=25)
    engine = HlmWorkerEngine()
    engine._require_full = True
    rows = engine.ingest_ws_message(
        {
            "topic": "execution.linear",
            "data": [
                {
                    "symbol": _SYM,
                    "execId": "exec-stale-25",
                    "orderId": "old-entry",
                    "orderLinkId": stale_link,
                    "side": "Buy",
                    "execQty": "500",
                    "execPrice": "0.12",
                    "execType": "Trade",
                    "execTime": "1700000000002",
                    "positionIdx": 1,
                }
            ],
        }
    )
    assert rows[0].get("applied") == "stale_entry_link_generation"


def test_stale_entry_link_does_not_promote_lagged_session_trade_generation(resilience_env, monkeypatch) -> None:
    from research_charts.hlm_live_real_store_v1 import load_real_session, save_real_session
    from research_charts.hlm_order_ownership_v1 import setup_order_link_id
    from research_charts.hlm_worker_engine_v1 import HlmWorkerEngine

    paths = resilience_env
    worker_dir = paths["ud"] / "hlm_worker"
    worker_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr("research_charts.hlm_worker_status_v1.worker_data_dir", lambda: worker_dir)
    worker_dir.joinpath(f"ledger_{_BASE}.json").write_text(
        json.dumps({"setup_id": _BASE, "symbol": _SYM, "trade_generation": 26, "fills": []}),
        encoding="utf-8",
    )
    lagged = _session(trade_generation=1, real_session_active=True, entry_submit_status="ORDER_CONFIRMED")
    lagged["entry_order_link_generation"] = 50
    save_real_session(lagged, root=paths["real_exec"])
    stale_link = setup_order_link_id(_BASE, "live-entry", generation=25)
    engine = HlmWorkerEngine()
    engine._require_full = True
    rows = engine.ingest_ws_message(
        {
            "topic": "execution.linear",
            "data": [
                {
                    "symbol": _SYM,
                    "execId": "exec-stale-no-heal",
                    "orderId": "old-entry",
                    "orderLinkId": stale_link,
                    "side": "Buy",
                    "execQty": "500",
                    "execPrice": "0.12",
                    "execType": "Trade",
                    "execTime": "1700000000003",
                    "positionIdx": 1,
                }
            ],
        }
    )
    assert rows[0].get("applied") == "stale_entry_link_generation"
    on_disk = load_real_session(_SYM, _SID, root=paths["real_exec"]) or {}
    assert int(on_disk.get("trade_generation") or 0) == 1


def test_pre_entry_sync_does_not_retire_when_session_persist_fails(resilience_env, monkeypatch) -> None:
    from research_charts.hlm_live_real_store_v1 import save_real_session
    from research_charts.hlm_worker_engine_v1 import HlmWorkerEngine, reconcile_stale_worker_accounting_before_new_entry

    paths = resilience_env
    worker_dir = paths["ud"] / "hlm_worker"
    worker_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr("research_charts.hlm_worker_status_v1.worker_data_dir", lambda: worker_dir)
    ledger_path = worker_dir / f"ledger_{_BASE}.json"
    ledger_path.write_text(
        json.dumps(
            {
                "setup_id": _BASE,
                "symbol": _SYM,
                "trade_generation": 25,
                "fills": [{"execution_id": "x", "action": "MAIN_LONG_OPEN", "side": "Buy", "positionIdx": 1, "qty": "1", "fill_price": "1", "order_link_id": "l", "timestamp": "t", "data_source": "WORKER"}],
            }
        ),
        encoding="utf-8",
    )
    flat = _session(trade_generation=1, real_session_active=False, entry_submit_status="ENTRY_POSITION_FLAT_RECONCILED")
    save_real_session(flat, root=paths["real_exec"])
    monkeypatch.setattr(
        "research_charts.hlm_worker_engine_v1.persist_monotonic_session_trade_generation",
        lambda *a, **k: {"ok": False, "reason": "session_trade_generation_persist_failed"},
    )
    recon = reconcile_stale_worker_accounting_before_new_entry(
        flat,
        symbol=_SYM,
        live_setup_id=_SID,
        long_qty=Decimal("0"),
        short_qty=Decimal("0"),
        open_orders=[],
        executor=_executor_qty_sequence(["0"]),
    )
    assert recon.get("blocked") is True
    engine = HlmWorkerEngine()
    st = engine.ensure_setup(_SYM, _BASE)
    assert st.recorded_trade_generation == 25


def test_monotonic_trade_generation_persist_survives_concurrent_updates(resilience_env) -> None:
    import threading

    from research_charts.hlm_live_real_store_v1 import load_real_session, save_real_session
    from research_charts.hlm_worker_engine_v1 import persist_monotonic_session_trade_generation

    paths = resilience_env
    base_doc = _session(trade_generation=1, real_session_active=False, entry_submit_status="ENTRY_POSITION_FLAT_RECONCILED")
    save_real_session(base_doc, root=paths["real_exec"])
    errors: list[str] = []

    def _bump(gen: int) -> None:
        doc = dict(base_doc)
        out = persist_monotonic_session_trade_generation(doc, gen, root=paths["real_exec"])
        if not out.get("ok"):
            errors.append(str(out.get("reason")))

    threads = [threading.Thread(target=_bump, args=(g,)) for g in (26, 27, 28)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors
    final = load_real_session(_SYM, _SID, root=paths["real_exec"]) or {}
    assert int(final.get("trade_generation") or 0) == 28