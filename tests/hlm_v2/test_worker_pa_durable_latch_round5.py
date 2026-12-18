"""Round 5: durable PA latch on same-revision confirmed disk (fail-open regression)."""

from __future__ import annotations

from collections import deque
from decimal import Decimal
from unittest.mock import MagicMock

import pytest

from hlm.persistence.session_patch import SESSION_PATCH_UNSET
from hlm.positions.confirmed_runtime import clear_position_authority_store
from hlm.reconciliation.post_fill_reconcile import (
    durable_pa_persist_failure_blocks_worker_economics,
    worker_position_economics_blocked,
)
from hlm.reconciliation.worker_dependent_evidence import (
    PA_PERSIST_FAILURE_REASON,
    merge_pa_persist_failure_block_onto_disk_doc,
)

_SYM = "DOGEUSDT"
_SID = "hlm-doge-pa-durable-live"
_BASE = _SID.replace("-live", "")


def test_merge_same_revision_confirmed_disk_applies_pa_marker() -> None:
    disk = {
        "state_revision": 5,
        "trade_generation": 2,
        "position_authority": {"freshness": "fresh", "current_long_qty": "200"},
        "confirmed_position_snapshot": {
            "status": "confirmed",
            "trade_generation": 2,
            "long_qty": "200",
            "short_qty": "0",
            "ledger_revision": "rev-1",
        },
    }
    session = {"trade_generation": 2}
    applied = merge_pa_persist_failure_block_onto_disk_doc(
        disk,
        session_doc=session,
        session_patch_unset=SESSION_PATCH_UNSET,
        pre_failure_baseline_revision=5,
    )
    assert applied is True
    assert "position_authority" not in disk
    assert disk["confirmed_position_snapshot"]["status"] == "stale"
    assert PA_PERSIST_FAILURE_REASON in disk["confirmed_position_snapshot"]["reconciliation_blockers"]


def test_merge_skips_only_when_rest_confirmation_seq_advanced() -> None:
    disk = {
        "state_revision": 7,
        "trade_generation": 2,
        "position_authority": {"freshness": "fresh", "current_long_qty": "250"},
        "confirmed_position_snapshot": {
            "status": "confirmed",
            "trade_generation": 2,
            "long_qty": "250",
            "ledger_revision": "rev-2",
            "rest_confirmation_seq": 4,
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
    assert applied is False
    assert disk["position_authority"]["current_long_qty"] == "250"
    assert disk["confirmed_position_snapshot"]["status"] == "confirmed"


def test_merge_applies_block_when_only_state_revision_advanced() -> None:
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
    assert PA_PERSIST_FAILURE_REASON in disk["confirmed_position_snapshot"]["reconciliation_blockers"]


def test_merge_skips_different_generation_confirmed_disk() -> None:
    disk = {
        "state_revision": 8,
        "trade_generation": 5,
        "position_authority": {"freshness": "fresh", "current_long_qty": "300"},
        "confirmed_position_snapshot": {
            "status": "confirmed",
            "trade_generation": 5,
            "long_qty": "300",
            "rest_confirmation_seq": 9,
        },
    }
    session = {"trade_generation": 2}
    applied = merge_pa_persist_failure_block_onto_disk_doc(
        disk,
        session_doc=session,
        session_patch_unset=SESSION_PATCH_UNSET,
        pre_failure_baseline_confirmation_seq=1,
    )
    assert applied is False
    assert disk["confirmed_position_snapshot"]["status"] == "confirmed"


@pytest.fixture
def durable_env(tmp_path, monkeypatch):
    from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation

    apply_hlm_test_isolation(monkeypatch, tmp_path)
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_LIVE_MOCK_EXECUTION", "1")
    clear_position_authority_store()
    yield tmp_path
    clear_position_authority_store()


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


def test_worker_tick_durable_block_and_next_tick_rest_not_snapshot_current(
    durable_env,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from research_charts.hlm_live_real_worker_bridge_v1 import process_real_worker_tick
    from research_charts.hlm_reconciliation_runtime_shim_v1 import _wire_reconciliation_runtime_ports
    from research_charts.hlm_setup_ledger_v1 import HlmAccountingState
    from research_charts.hlm_worker_engine_v1 import HlmWorkerEngine

    _wire_reconciliation_runtime_ports()
    disk_session = _confirmed_disk_session()

    def _persist_patch(sym, sid, patch, **kwargs):
        if not isinstance(patch, dict):
            return disk_session
        if kwargs.get("expected_trade_generation") is not None:
            disk_gen = disk_session.get("trade_generation")
            exp = kwargs["expected_trade_generation"]
            if disk_gen is not None and exp is not None and str(disk_gen) != str(exp):
                from hlm.persistence.session_revision import RealSessionPersistError

                raise RealSessionPersistError("position_authority_trade_generation_mismatch")
        for k, v in patch.items():
            if v is SESSION_PATCH_UNSET:
                disk_session.pop(k, None)
            else:
                disk_session[k] = v
        return disk_session

    def _persist_authoritative_fail(**kwargs):
        from hlm.persistence.session_revision import RealSessionPersistError

        raise RealSessionPersistError("disk fail")

    monkeypatch.setattr(
        "hlm.reconciliation.position_authority_integration.persist_authoritative_position_authority",
        _persist_authoritative_fail,
    )
    monkeypatch.setattr(
        "research_charts.hlm_position_authority_integration_v1.persist_authoritative_position_authority",
        _persist_authoritative_fail,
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

    reconcile_meta: list[dict] = []
    be_calls: list[dict] = []

    def _reconcile_after_worker_fills(**kw):
        reconcile_meta.append({"confirmed": True})
        snap = dict(kw["session_doc"].get("confirmed_position_snapshot") or {})
        if str(snap.get("status") or "") == "confirmed" and not snap.get("reconciliation_blockers"):
            return {
                "ok": True,
                "skipped": True,
                "reason": "snapshot_current",
                "actual_exchange_writes": 0,
            }
        snap.update(
            {
                "schema": "hlm_confirmed_position_snapshot_v1",
                "status": "confirmed",
                "trade_generation": 2,
                "long_qty": "200",
                "short_qty": "0",
                "ledger_revision": "rev-rest-fresh",
                "reconciliation_blockers": [],
            }
        )
        kw["session_doc"]["confirmed_position_snapshot"] = snap
        kw["session_doc"]["position_authority"] = {"freshness": "fresh", "current_long_qty": "200"}
        return {"ok": True, "skipped": False, "confirmed": True, "actual_exchange_writes": 0}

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
        "research_charts.hlm_worker_engine_v1.ensure_worker_accounting_matches_session",
        lambda *a, **k: None,
    )
    monkeypatch.setattr(
        "research_charts.hlm_worker_engine_v1.maybe_correct_phantom_worker_short",
        lambda *a, **k: None,
    )
    monkeypatch.setattr(
        "research_charts.hlm_position_authority_integration_v1.resolve_trade_generation_for_live_setup",
        lambda **kw: 2,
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

    engine = HlmWorkerEngine()
    st = engine.ensure_setup(_SYM, _BASE)
    st.accounting = HlmAccountingState(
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
    monkeypatch.setattr(
        "research_charts.hlm_worker_engine_v1.registry_snapshot",
        lambda: {"symbol_setups": {_SYM: _BASE}},
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_real_worker_bridge_v1.get_engine",
        lambda **kw: engine,
    )

    msg = {
        "topic": "position.linear",
        "data": [{"symbol": _SYM, "positionIdx": 1, "size": "200", "side": "Buy", "avgPrice": "0.1", "seq": 9}],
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

    out1 = process_real_worker_tick(
        symbol=_SYM,
        live_setup_id=_SID,
        setup_id=_BASE,
        executor=fake_sess.executor,
        observe_only=False,
        open_orders=[],
    )

    assert PA_PERSIST_FAILURE_REASON in (
        (disk_session.get("confirmed_position_snapshot") or {}).get("reconciliation_blockers") or []
    )
    assert durable_pa_persist_failure_blocks_worker_economics(disk_session)
    assert out1.get("position_reconciliation_blocked") is True
    assert st.pa_persist_economics_latched_generation == 2

    out2 = process_real_worker_tick(
        symbol=_SYM,
        live_setup_id=_SID,
        setup_id=_BASE,
        executor=fake_sess.executor,
        observe_only=False,
        open_orders=[],
    )
    assert out2.get("position_reconciliation_blocked") is True
    assert not be_calls
    assert durable_pa_persist_failure_blocks_worker_economics(disk_session)
    assert st.pa_persist_economics_latched_generation == 2


def test_recovery_narrow_patch_rejects_newer_disk_generation(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    from research_charts.hlm_persistence_runtime_shim_v1 import _wire_persistence_runtime_ports
    from hlm.persistence.real_session_store import persist_real_session_patch, save_real_session
    from hlm.persistence.session_revision import RealSessionPersistError
    from hlm.reconciliation.worker_dependent_evidence import pa_economics_recovery_session_patch

    _wire_persistence_runtime_ports()
    sym, sid = _SYM, _SID
    save_real_session(
        {
            "symbol": sym,
            "live_setup_id": sid,
            "trade_generation": 3,
            "state_revision": 5,
            "confirmed_position_snapshot": {"status": "confirmed", "trade_generation": 3},
            "position_authority": {"freshness": "fresh", "current_long_qty": "200"},
        },
        root=tmp_path,
    )
    patch = pa_economics_recovery_session_patch(
        {
            "trade_generation": 2,
            "confirmed_position_snapshot": {"status": "confirmed", "trade_generation": 2, "long_qty": "1"},
            "position_authority": {"freshness": "fresh", "current_long_qty": "1"},
        }
    )
    with pytest.raises(RealSessionPersistError, match="trade_generation"):
        persist_real_session_patch(
            sym,
            sid,
            patch,
            root=tmp_path,
            expected_trade_generation=2,
        )

def test_publish_confirmed_increments_rest_confirmation_seq_identical_ledger() -> None:
    from unittest.mock import MagicMock
    from decimal import Decimal

    from hlm.reconciliation.post_fill_reconcile import _publish_confirmed

    session_doc = {
        "confirmed_position_snapshot": {
            "status": "confirmed",
            "rest_confirmation_seq": 5,
            "ledger_revision": "rev-same",
        }
    }
    ledger = MagicMock(
        symbol="DOGEUSDT",
        long_avg=Decimal("0.1"),
        short_avg=None,
        long_qty=Decimal("100"),
        short_qty=Decimal("0"),
        realized_gross_pnl=Decimal("0"),
        fees_paid=Decimal("0"),
        funding_net=Decimal("0"),
        ledger_revision="rev-same",
    )
    snap = _publish_confirmed(
        session_doc=session_doc,
        ledger=ledger,
        norm={"long_qty": "100", "short_qty": "0"},
        authority_bundle={"freshness": "fresh", "current_long_qty": "100"},
        applied_batch=[],
        rest_meta={"transport_ok": True},
        trade_generation=2,
        live_setup_id="hlm-test-live",
    )
    assert snap["rest_confirmation_seq"] == 6
    assert snap["ledger_revision"] == "rev-same"


def test_unresolved_pa_persist_fault_blocks_economics_without_disk_marker() -> None:
    from hlm.reconciliation.post_fill_reconcile import (
        durable_pa_persist_failure_blocks_worker_economics,
        worker_position_economics_blocked,
    )

    session = {
        "trade_generation": 2,
        "confirmed_position_snapshot": {
            "status": "confirmed",
            "trade_generation": 2,
            "rest_confirmation_seq": 2,
            "reconciliation_blockers": [],
        },
    }
    assert not durable_pa_persist_failure_blocks_worker_economics(session)
    assert durable_pa_persist_failure_blocks_worker_economics(
        session,
        unresolved_pa_persist_fault=True,
    )
    assert worker_position_economics_blocked(
        session,
        unresolved_pa_persist_fault=True,
    )


def test_reconcile_blocks_snapshot_current_when_pa_fault_flag(durable_env, monkeypatch) -> None:
    from decimal import Decimal
    from unittest.mock import MagicMock

    from research_charts.hlm_reconciliation_runtime_shim_v1 import _wire_reconciliation_runtime_ports
    from research_charts.hlm_setup_ledger_v1 import HlmAccountingState
    from hlm.reconciliation.post_fill_reconcile import reconcile_after_worker_fills

    _wire_reconciliation_runtime_ports()
    called = []

    def _reconcile_positions(**kwargs):
        called.append(kwargs)
        return {
            "ok": True,
            "positions": [{"symbol": "DOGEUSDT", "side": "Buy", "size": "200", "avgPrice": "0.1"}],
            "positions_read": {"observation_timestamp": 1735689600.0, "received_timestamp": 1735689600.0},
        }

    executor = MagicMock(reconcile_positions=_reconcile_positions)
    session_doc = {
        "symbol": "DOGEUSDT",
        "trade_generation": 2,
        "confirmed_position_snapshot": {
            "status": "confirmed",
            "trade_generation": 2,
            "ledger_revision": "rev-durable",
            "long_qty": "200",
            "short_qty": "0",
            "rest_confirmation_seq": 2,
            "reconciliation_blockers": [],
        },
    }
    ledger = HlmAccountingState(
        hedge_setup_id="base",
        symbol="DOGEUSDT",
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
    out = reconcile_after_worker_fills(
        symbol="DOGEUSDT",
        live_setup_id="hlm-test-live",
        session_doc=session_doc,
        ledger=ledger,
        applied_execution_ids=[],
        executor=executor,
        block_snapshot_current=True,
    )
    assert out.get("reason") != "snapshot_current"
    assert called, "expected REST reconcile when snapshot_current blocked"


def test_worker_recreation_fault_blocks_until_rest_confirms(durable_env, monkeypatch) -> None:
    from decimal import Decimal
    from collections import deque
    from unittest.mock import MagicMock

    from research_charts.hlm_live_real_worker_bridge_v1 import process_real_worker_tick
    from research_charts.hlm_reconciliation_runtime_shim_v1 import _wire_reconciliation_runtime_ports
    from research_charts.hlm_setup_ledger_v1 import HlmAccountingState
    from research_charts.hlm_worker_engine_v1 import HlmWorkerEngine

    _wire_reconciliation_runtime_ports()
    disk_session = _confirmed_disk_session()
    disk_session["state_revision"] = 8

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
        lambda *a, **k: disk_session,
    )
    monkeypatch.setattr(
        "research_charts.hlm_worker_execution_fault_v1.unresolved_pa_persist_fault_for_setup",
        lambda **kw: {
            "stage": "position_authority_persist_durable_block",
            "live_setup_id": kw.get("live_setup_id"),
            "trade_generation": kw.get("trade_generation"),
        },
    )
    reconcile_flags: list[bool] = []
    from research_charts import hlm_central_post_fill_reconcile_v1 as pfr

    real_reconcile = pfr.reconcile_after_worker_fills

    def _reconcile_wrapper(**kw):
        reconcile_flags.append(bool(kw.get("block_snapshot_current")))
        out = real_reconcile(**kw)
        if kw.get("block_snapshot_current") and out.get("skipped") and out.get("reason") == "snapshot_current":
            raise AssertionError("snapshot_current must not run under PA fault")
        return out

    monkeypatch.setattr(pfr, "reconcile_after_worker_fills", _reconcile_wrapper)

    engine = HlmWorkerEngine()
    st = engine.ensure_setup(_SYM, _BASE)
    st.accounting = HlmAccountingState(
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
    st.pa_persist_economics_latched_generation = None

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
        lambda **kw: (_ for _ in ()).throw(AssertionError("p1hfg should not run")),
    )
    monkeypatch.setattr(
        "research_charts.hlm_worker_execution_fault_v1.record_worker_execution_fault",
        lambda **kw: None,
    )
    fake_sess = MagicMock(
        executor=MagicMock(reconcile_positions=lambda **k: {"ok": True, "positions": []}),
        submit_line_order=MagicMock(return_value={"ok": True, "actual_exchange_writes": 0}),
    )
    monkeypatch.setattr("research_charts.hlm_live_real_session_v1.HlmLiveRealSession.open", lambda *a, **k: fake_sess)

    out = process_real_worker_tick(
        symbol=_SYM,
        live_setup_id=_SID,
        setup_id=_BASE,
        executor=fake_sess.executor,
        observe_only=False,
        open_orders=[],
    )
    assert out.get("position_reconciliation_blocked") is True
    assert reconcile_flags and reconcile_flags[0] is True
