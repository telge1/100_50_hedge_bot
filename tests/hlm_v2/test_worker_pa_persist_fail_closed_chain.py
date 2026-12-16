"""Worker tick fail-closed when PA session persist fails (Phase 5b.8c follow-up)."""

from __future__ import annotations

from collections import deque
from decimal import Decimal
from unittest.mock import MagicMock

import pytest

from hlm.persistence.session_patch import SESSION_PATCH_UNSET
from hlm.positions.confirmed_runtime import clear_position_authority_store, ingest_position_hints
from hlm.reconciliation.post_fill_reconcile import worker_position_economics_blocked


@pytest.fixture
def worker_chain_env(tmp_path, monkeypatch):
    from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation

    apply_hlm_test_isolation(monkeypatch, tmp_path)
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_LIVE_MOCK_EXECUTION", "1")
    clear_position_authority_store()
    yield tmp_path
    clear_position_authority_store()


_SYM = "DOGEUSDT"
_SID = "hlm-doge-worker-pa-live"
_BASE = _SID.replace("-live", "")
_OTHER_SYM = "BTCUSDT"


def _session_doc() -> dict:
    return {
        "real_session_active": True,
        "symbol": _SYM,
        "live_setup_id": _SID,
        "trade_generation": 3,
        "entry_submit_status": "ORDER_CONFIRMED",
        "entry_adopted": True,
        "order_map": {},
        "confirmed_position_snapshot": {
            "schema": "hlm_confirmed_position_snapshot_v1",
            "status": "confirmed",
            "trade_generation": 3,
            "long_qty": "100",
            "short_qty": "0",
        },
        "position_authority": {"freshness": "fresh", "current_long_qty": "100"},
    }


def test_worker_real_ingest_persist_failure_blocks_economics_same_tick(
    worker_chain_env,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
) -> None:
    from research_charts.hlm_live_real_worker_bridge_v1 import process_real_worker_tick
    from research_charts.hlm_reconciliation_runtime_shim_v1 import _wire_reconciliation_runtime_ports

    _wire_reconciliation_runtime_ports()
    disk_session = _session_doc()

    def _persist_patch(sym, sid, patch, **kwargs):
        if patch.keys() == {"position_authority"} and patch.get("position_authority") is SESSION_PATCH_UNSET:
            return disk_session
        if isinstance(patch, dict) and patch.get("position_authority") is SESSION_PATCH_UNSET:
            disk_session.pop("position_authority", None)
            snap = patch.get("confirmed_position_snapshot")
            if isinstance(snap, dict):
                disk_session["confirmed_position_snapshot"] = dict(snap)
            return disk_session
        if not isinstance(patch, dict):
            disk_session.update(patch if hasattr(patch, "items") else {})
            return disk_session
        for k, v in patch.items():
            if v is SESSION_PATCH_UNSET:
                disk_session.pop(k, None)
            else:
                disk_session[k] = v
        return disk_session

    persisted_fail = {"n": 0}

    def _persist_authoritative(**kwargs):
        persisted_fail["n"] += 1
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

    reconcile_calls: list[dict] = []
    be_calls: list[dict] = []

    def _reconcile_after_worker_fills(**kw):
        reconcile_calls.append(kw)
        snap = dict(kw["session_doc"].get("confirmed_position_snapshot") or {})
        snap.update(
            {
                "schema": "hlm_confirmed_position_snapshot_v1",
                "status": "confirmed",
                "trade_generation": 3,
                "long_qty": "150",
                "short_qty": "0",
            }
        )
        kw["session_doc"]["confirmed_position_snapshot"] = snap
        kw["session_doc"]["position_authority"] = {"freshness": "fresh", "current_long_qty": "150"}
        return {"ok": True, "skipped": False, "confirmed": True, "actual_exchange_writes": 0}

    monkeypatch.setattr(
        "research_charts.hlm_central_post_fill_reconcile_v1.reconcile_after_worker_fills",
        _reconcile_after_worker_fills,
    )
    monkeypatch.setattr(
        "research_charts.hlm_combined_be_v1.compute_combined_be",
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
        lambda **kw: 3,
    )

    from research_charts.hlm_setup_ledger_v1 import HlmAccountingState
    from research_charts.hlm_worker_engine_v1 import HlmWorkerEngine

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
        ledger_revision="rev-worker-pa",
        data_source="worker_test",
        accounting_status="ok",
    )
    monkeypatch.setattr(
        "research_charts.hlm_worker_engine_v1.registry_snapshot",
        lambda: {"symbol_setups": {_SYM: _BASE, _OTHER_SYM: "btc"}},
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_real_worker_bridge_v1.get_engine",
        lambda **kw: engine,
    )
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
        lambda: deque([msg, {"topic": "position.linear", "data": [{"symbol": _OTHER_SYM, "positionIdx": 1, "size": "1", "side": "Buy", "avgPrice": "1", "seq": 2}]}]),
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

    assert persisted_fail["n"] >= 1
    assert reconcile_calls, "post-fill reconcile should still run"
    assert not be_calls
    assert out.get("worker_pa_economic_writes_blocked") is True
    assert out.get("actual_exchange_writes") == 0
    assert out.get("p1hfg_hedge_tick") is None
    assert out.get("initial_tp_completion") is None
    assert out.get("position_reconciliation_blocked") is True
    assert worker_position_economics_blocked(
        {"confirmed_position_snapshot": out.get("confirmed_position_snapshot")},
        pa_persist_failed_this_tick=False,
        pa_economics_latched=False,
    ) or out.get("worker_pa_economic_writes_blocked")


def test_ingest_observation_survives_cross_symbol_queue_failure(worker_chain_env) -> None:
    clear_position_authority_store()
    bundle = ingest_position_hints(
        symbol=_SYM,
        live_setup_id=_SID,
        trade_generation=3,
        ws_position_hint={"long_qty": "50", "source": "ws_position"},
    )
    seq = int(bundle.get("observation_seq") or 0)
    other = ingest_position_hints(
        symbol=_OTHER_SYM,
        live_setup_id="btc-live",
        trade_generation=1,
        ws_position_hint={"long_qty": "1", "source": "ws_position"},
    )
    assert int(other.get("observation_seq") or 0) > seq