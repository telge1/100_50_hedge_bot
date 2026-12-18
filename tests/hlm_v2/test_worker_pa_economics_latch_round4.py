"""Round 4: PA-only economics gate + multi-tick latch/recovery."""

from __future__ import annotations

from collections import deque
from decimal import Decimal
from unittest.mock import MagicMock

import pytest

from hlm.persistence.session_patch import SESSION_PATCH_UNSET
from hlm.positions.confirmed_runtime import clear_position_authority_store
from hlm.reconciliation.post_fill_reconcile import (
    dependent_position_writes_blocked,
    durable_pa_persist_failure_blocks_worker_economics,
    worker_position_economics_blocked,
)
from hlm.reconciliation.worker_dependent_evidence import PA_PERSIST_FAILURE_REASON

_SYM = "DOGEUSDT"
_SID = "hlm-doge-pa-latch-live"
_BASE = _SID.replace("-live", "")


def test_non_pa_stale_does_not_block_worker_economics() -> None:
    session = {
        "confirmed_position_snapshot": {
            "schema": "hlm_confirmed_position_snapshot_v1",
            "status": "stale",
            "reconciliation_blockers": ["rest_reconcile_pending"],
        }
    }
    assert dependent_position_writes_blocked(session)
    assert not durable_pa_persist_failure_blocks_worker_economics(session)
    assert not worker_position_economics_blocked(session)


def test_durable_pa_marker_blocks_until_latch_cleared() -> None:
    session = {
        "trade_generation": 3,
        "confirmed_position_snapshot": {
            "status": "stale",
            "trade_generation": 3,
            "reconciliation_blockers": [PA_PERSIST_FAILURE_REASON],
        },
    }
    assert durable_pa_persist_failure_blocks_worker_economics(session)
    assert worker_position_economics_blocked(session)


@pytest.fixture
def latch_tick_env(tmp_path, monkeypatch):
    from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation

    apply_hlm_test_isolation(monkeypatch, tmp_path)
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_LIVE_MOCK_EXECUTION", "1")
    clear_position_authority_store()
    yield tmp_path
    clear_position_authority_store()


def _session_doc(gen: int = 3) -> dict:
    return {
        "real_session_active": True,
        "symbol": _SYM,
        "live_setup_id": _SID,
        "trade_generation": gen,
        "state_revision": 2,
        "entry_submit_status": "ORDER_CONFIRMED",
        "entry_adopted": True,
        "order_map": {},
        "position_authority": {"freshness": "fresh", "current_long_qty": "100"},
        "confirmed_position_snapshot": {
            "schema": "hlm_confirmed_position_snapshot_v1",
            "status": "confirmed",
            "trade_generation": gen,
            "reconciliation_blockers": [],
            "long_qty": "100",
            "short_qty": "0",
            "ledger_revision": "rev-latch",
        },
    }


def _wire_worker_tick_mocks(monkeypatch, disk_session: dict, *, persist_pa_fail: bool, reconcile_seq: list[int]):
    from research_charts.hlm_reconciliation_runtime_shim_v1 import _wire_reconciliation_runtime_ports

    _wire_reconciliation_runtime_ports()

    def _persist_patch(sym, sid, patch, **kwargs):
        if not isinstance(patch, dict):
            disk_session.update(patch if hasattr(patch, "items") else {})
            return disk_session
        for k, v in patch.items():
            if v is SESSION_PATCH_UNSET:
                disk_session.pop(k, None)
            else:
                disk_session[k] = v
        return disk_session

    if persist_pa_fail:

        def _persist_authoritative(**kwargs):
            from hlm.persistence.session_revision import RealSessionPersistError

            raise RealSessionPersistError("disk fail")

        monkeypatch.setattr(
            "hlm.reconciliation.position_authority_integration.persist_authoritative_position_authority",
            _persist_authoritative,
        )
        monkeypatch.setattr(
            "research_charts.hlm_position_authority_integration_v1.persist_authoritative_position_authority",
            _persist_authoritative,
        )

    monkeypatch.setattr(
        "research_charts.hlm_live_real_worker_bridge_v1.real_session_active",
        lambda sym, sid: True,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_real_worker_bridge_v1.load_real_session",
        lambda sym, sid: dict(disk_session),
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_real_worker_bridge_v1.persist_real_session_patch",
        _persist_patch,
    )

    def _mutate(sym, sid, mutator, **kw):
        doc = dict(disk_session)
        mutator(doc)
        disk_session.clear()
        disk_session.update(doc)
        return doc

    monkeypatch.setattr("research_charts.hlm_live_real_store_v1.mutate_real_session", _mutate)
    reconcile_seq.append(0)

    def _reconcile_after_worker_fills(**kw):
        reconcile_seq[0] += 1
        snap = dict(kw["session_doc"].get("confirmed_position_snapshot") or {})
        snap.update(
            {
                "schema": "hlm_confirmed_position_snapshot_v1",
                "status": "confirmed",
                "trade_generation": kw["session_doc"].get("trade_generation"),
                "long_qty": "150",
                "short_qty": "0",
                "reconciliation_blockers": [],
            }
        )
        kw["session_doc"]["confirmed_position_snapshot"] = snap
        kw["session_doc"]["position_authority"] = {"freshness": "fresh", "current_long_qty": "150"}
        return {"ok": True, "skipped": False, "confirmed": True, "actual_exchange_writes": 0}

    be_calls: list[dict] = []

    monkeypatch.setattr(
        "research_charts.hlm_central_post_fill_reconcile_v1.reconcile_after_worker_fills",
        _reconcile_after_worker_fills,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_real_worker_bridge_v1.compute_combined_be",
        lambda *a, **k: (be_calls.append({}) or MagicMock(to_dict=lambda: {})),
    )
    monkeypatch.setattr(
        "research_charts.hlm_hedge_execution_v1.process_p1hfg_tick",
        lambda **kw: (_ for _ in ()).throw(AssertionError("p1hfg should not run")),
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_flat_position_reconcile_v1.maybe_flat_reconcile_at_worker_tick",
        lambda **kw: None,
    )
    monkeypatch.setattr(
        "research_charts.hlm_worker_execution_fault_v1.record_worker_execution_fault",
        lambda **kw: None,
    )
    monkeypatch.setattr(
        "research_charts.hlm_worker_execution_fault_v1.clear_worker_execution_fault",
        lambda **kw: None,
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
        "research_charts.hlm_position_authority_integration_v1.resolve_trade_generation_for_live_setup",
        lambda **kw: disk_session.get("trade_generation"),
    )
    monkeypatch.setattr(
        "research_charts.hlm_hedge_execution_gate_v1.hedge_execution_writes_allowed",
        lambda: True,
    )
    from tests.hlm_v2._worker_preview_mock_v1 import worker_tick_preview_loader

    monkeypatch.setattr(
        "research_charts.hlm_live_store_v1.load_preview",
        worker_tick_preview_loader(symbol=_SYM, live_setup_id=_SID),
    )
    return be_calls


def _run_tick(monkeypatch, engine, st, *, disk_session: dict):
    from research_charts.hlm_live_real_worker_bridge_v1 import process_real_worker_tick

    msg = {
        "topic": "position.linear",
        "data": [
            {
                "symbol": _SYM,
                "positionIdx": 1,
                "size": "100",
                "side": "Buy",
                "avgPrice": "0.1",
                "seq": 1,
            }
        ],
    }
    monkeypatch.setattr(
        "research_charts.hlm_live_real_worker_bridge_v1._message_queue",
        lambda: deque([msg]),
    )
    fake_sess = MagicMock(
        executor=MagicMock(reconcile_positions=lambda **k: {"ok": True, "positions": []}),
        submit_line_order=MagicMock(return_value={"ok": True, "actual_exchange_writes": 0}),
    )
    monkeypatch.setattr("research_charts.hlm_live_real_session_v1.HlmLiveRealSession.open", lambda *a, **k: fake_sess)
    return process_real_worker_tick(
        symbol=_SYM,
        live_setup_id=_SID,
        setup_id=_BASE,
        executor=fake_sess.executor,
        observe_only=False,
        open_orders=[],
    )


def test_repeated_tick_pa_latch_then_recovery(latch_tick_env, monkeypatch, tmp_path):
    from research_charts.hlm_setup_ledger_v1 import HlmAccountingState
    from research_charts.hlm_worker_engine_v1 import HlmWorkerEngine

    disk = _session_doc()
    reconcile_seq: list[int] = []
    be_calls = _wire_worker_tick_mocks(monkeypatch, disk, persist_pa_fail=True, reconcile_seq=reconcile_seq)

    engine = HlmWorkerEngine()
    st = engine.ensure_setup(_SYM, _BASE)
    st.accounting = HlmAccountingState(
        hedge_setup_id=_BASE,
        symbol=_SYM,
        original_main_position_qty=None,
        long_qty=Decimal("100"),
        long_avg=None,
        short_qty=Decimal("0"),
        short_avg=None,
        realized_gross_pnl=Decimal("0"),
        fees_paid=Decimal("0"),
        funding_net=Decimal("0"),
        fill_count=0,
        ledger_revision="rev-latch",
        data_source="worker_test",
        accounting_status="ok",
    )
    monkeypatch.setattr(
        "research_charts.hlm_worker_engine_v1.registry_snapshot",
        lambda: {"symbol_setups": {_SYM: _BASE}},
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_real_worker_bridge_v1.get_engine",
        lambda **kw: engine,
    )

    out1 = _run_tick(monkeypatch, engine, st, disk_session=disk)
    assert out1.get("position_reconciliation_blocked") is True
    assert not be_calls
    assert reconcile_seq[0] == 1
    assert PA_PERSIST_FAILURE_REASON in (
        (disk.get("confirmed_position_snapshot") or {}).get("reconciliation_blockers") or []
    )

    def _persist_authoritative_ok(**kwargs):
        from hlm.reconciliation.position_authority_integration import session_patch_from_position_authority

        bundle = kwargs.get("bundle") or {}
        patch = session_patch_from_position_authority(bundle, accounting=kwargs.get("accounting"))
        if patch:
            sym = kwargs["symbol"]
            sid = kwargs["live_setup_id"]
            from research_charts.hlm_live_real_worker_bridge_v1 import persist_real_session_patch

            persist_real_session_patch(sym, sid, patch)
        return bundle

    monkeypatch.setattr(
        "hlm.reconciliation.position_authority_integration.persist_authoritative_position_authority",
        _persist_authoritative_ok,
    )
    monkeypatch.setattr(
        "research_charts.hlm_position_authority_integration_v1.persist_authoritative_position_authority",
        _persist_authoritative_ok,
    )

    out2 = _run_tick(monkeypatch, engine, st, disk_session=disk)
    assert out2.get("position_reconciliation_blocked") is False
    assert be_calls, "combined BE should resume after durable PA recovery"
    assert PA_PERSIST_FAILURE_REASON not in (
        (disk.get("confirmed_position_snapshot") or {}).get("reconciliation_blockers") or []
    )


def test_old_generation_pa_failure_not_applied_to_new_trade(latch_tick_env, monkeypatch):
    from hlm.reconciliation.worker_dependent_evidence import pa_persist_failure_row_applies_to_session

    session = {"trade_generation": 5, "live_setup_id": _SID, "symbol": _SYM}
    old_row = {
        "position_authority_persist_failed": True,
        "symbol": _SYM,
        "live_setup_id": _SID,
        "trade_generation": 4,
    }
    assert not pa_persist_failure_row_applies_to_session(old_row, symbol=_SYM, live_setup_id=_SID, session_doc=session)