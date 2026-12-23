"""TG53 Plan B — process-bound startup authority across per-tick engine instances."""

from __future__ import annotations

from collections import deque
from decimal import Decimal
from unittest.mock import MagicMock

import pytest

_SYM = "DOGEUSDT"
_SID = "hlm-doge-tg53-live"
_BASE = _SID.replace("-live", "")
_TG = 52


def _confirmed_session(*, tg: int | None = _TG, ledger_rev: str = "rev-a") -> dict:
    snap_tg = tg if tg is not None else 0
    return {
        "real_session_active": True,
        "symbol": _SYM,
        "live_setup_id": _SID,
        "trade_generation": tg,
        "state_revision": 5,
        "entry_submit_status": "ORDER_CONFIRMED",
        "entry_adopted": True,
        "order_map": {},
        "position_authority": {"freshness": "fresh", "current_long_qty": "200"},
        "confirmed_position_snapshot": {
            "schema": "hlm_confirmed_position_snapshot_v1",
            "status": "confirmed",
            "trade_generation": snap_tg,
            "long_qty": "200",
            "short_qty": "0",
            "ledger_revision": ledger_rev,
            "rest_confirmation_seq": 2,
            "reconciliation_blockers": [],
        },
    }


def _accounting(*, ledger_rev: str = "rev-a") -> object:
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
        ledger_revision=ledger_rev,
        data_source="worker_test",
        accounting_status="ok",
    )


def _persist_ledger_disk(monkeypatch, tmp_path, *, ledger_rev: str = "rev-a", tg: int = _TG) -> None:
    from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
    from research_charts.hlm_worker_engine_v1 import HlmWorkerEngine

    apply_hlm_test_isolation(monkeypatch, tmp_path)
    engine = HlmWorkerEngine()
    st = engine.ensure_setup(_SYM, _BASE)
    st.accounting = _accounting(ledger_rev=ledger_rev)
    st.recorded_trade_generation = tg
    engine._persist_fills(st)


def _wire_peripheral_no_engine_pin(monkeypatch, *, disk_session: dict) -> MagicMock:
    """Mocks surrounding worker tick — does **not** replace get_engine (fresh engine each call)."""
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_ENABLED", "1")
    monkeypatch.setenv("HLM_LIVE_MOCK_EXECUTION", "1")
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
        "research_charts.hlm_live_full_trade_closure_v1.process_full_trade_be_closure_tick",
        lambda **kw: {"skipped": True},
    )
    from tests.hlm_v2._worker_preview_mock_v1 import worker_tick_preview_loader

    monkeypatch.setattr(
        "research_charts.hlm_live_store_v1.load_preview",
        worker_tick_preview_loader(symbol=_SYM, live_setup_id=_SID),
    )
    monkeypatch.setattr(
        "research_charts.hlm_position_authority_integration_v1.resolve_trade_generation_for_live_setup",
        lambda **kw: disk_session.get("trade_generation"),
    )
    monkeypatch.setattr(
        "research_charts.hlm_hedge_execution_gate_v1.hedge_execution_writes_allowed",
        lambda: True,
    )
    monkeypatch.setattr(
        "research_charts.hlm_worker_execution_fault_v1.unresolved_pa_persist_fault_for_setup",
        lambda **kw: None,
    )
    monkeypatch.setattr(
        "research_charts.hlm_worker_execution_fault_v1.clear_worker_execution_fault",
        lambda **kw: None,
    )
    fake_sess = MagicMock(
        executor=MagicMock(
            reconcile_positions=lambda **k: {
                "ok": True,
                "positions": [{"symbol": _SYM, "side": "Buy", "size": "200", "avgPrice": "0.1"}],
                "positions_read": {"observation_timestamp": 1735689600.0, "received_timestamp": 1735689600.0},
            }
        ),
        submit_line_order=MagicMock(return_value={"ok": True, "actual_exchange_writes": 0}),
    )
    monkeypatch.setattr("research_charts.hlm_live_real_session_v1.HlmLiveRealSession.open", lambda *a, **k: fake_sess)
    return fake_sess


@pytest.fixture
def lifetime_env(tmp_path, monkeypatch):
    from hlm.positions.confirmed_runtime import clear_position_authority_store
    from research_charts.hlm_live_real_worker_bridge_v1 import _STARTUP_AUTHORITY_GENERATIONS

    _STARTUP_AUTHORITY_GENERATIONS.clear()
    clear_position_authority_store()
    _persist_ledger_disk(monkeypatch, tmp_path)
    yield tmp_path
    _STARTUP_AUTHORITY_GENERATIONS.clear()
    clear_position_authority_store()


def _counting_get_engine(monkeypatch):
    import research_charts.hlm_live_real_worker_bridge_v1 as bridge

    calls: list[int] = []
    real = bridge.get_engine

    def _wrap(**kw):
        calls.append(1)
        return real(**kw)

    monkeypatch.setattr(bridge, "get_engine", _wrap)
    return calls


def test_fresh_engine_second_tick_snapshot_current_skip(lifetime_env, monkeypatch) -> None:
    from research_charts import hlm_central_post_fill_reconcile_v1 as pfr
    from research_charts.hlm_live_real_worker_bridge_v1 import process_real_worker_tick
    from research_charts.hlm_reconciliation_runtime_shim_v1 import _wire_reconciliation_runtime_ports

    _wire_reconciliation_runtime_ports()
    disk = _confirmed_session()
    fake_sess = _wire_peripheral_no_engine_pin(monkeypatch, disk_session=disk)
    ge_calls = _counting_get_engine(monkeypatch)
    reconcile_meta: list[dict] = []
    p1hfg_calls: list[int] = []

    def _wrap(**kw):
        block = bool(kw.get("block_snapshot_current"))
        meta = {"block": block, "reason": None}
        if block:
            snap = dict(kw["session_doc"]["confirmed_position_snapshot"])
            snap["rest_confirmation_seq"] = int(snap.get("rest_confirmation_seq") or 0) + 1
            kw["session_doc"]["confirmed_position_snapshot"] = snap
            out = {"ok": True, "skipped": False, "confirmed": True, "actual_exchange_writes": 0}
        else:
            out = {"ok": True, "skipped": True, "reason": "snapshot_current", "actual_exchange_writes": 0}
        meta["reason"] = out.get("reason")
        reconcile_meta.append(meta)
        return out

    monkeypatch.setattr(pfr, "reconcile_after_worker_fills", _wrap)
    monkeypatch.setattr(
        "research_charts.hlm_live_real_worker_bridge_v1.persist_real_session_patch",
        lambda *a, **k: disk,
    )
    monkeypatch.setattr(
        "research_charts.hlm_hedge_execution_v1.process_p1hfg_tick",
        lambda **kw: (p1hfg_calls.append(1) or {"ok": True}),
    )

    process_real_worker_tick(
        symbol=_SYM,
        live_setup_id=_SID,
        setup_id=_BASE,
        executor=fake_sess.executor,
        observe_only=False,
        open_orders=[],
    )
    assert reconcile_meta[0]["block"] is True
    engine2 = __import__(
        "research_charts.hlm_live_real_worker_bridge_v1", fromlist=["get_engine"]
    ).get_engine(symbol=_SYM, setup_id=_SID)
    st2 = engine2.ensure_setup(_SYM, _BASE)
    assert st2.startup_authority_established_generation is None

    process_real_worker_tick(
        symbol=_SYM,
        live_setup_id=_SID,
        setup_id=_BASE,
        executor=fake_sess.executor,
        observe_only=False,
        open_orders=[],
    )
    assert len(ge_calls) >= 2
    assert reconcile_meta[1]["block"] is False
    assert reconcile_meta[1]["reason"] == "snapshot_current"
    assert p1hfg_calls


def test_no_authority_without_confirmed_reconcile(lifetime_env, monkeypatch) -> None:
    from research_charts.hlm_live_real_worker_bridge_v1 import (
        _STARTUP_AUTHORITY_GENERATIONS,
        process_real_worker_tick,
    )

    _STARTUP_AUTHORITY_GENERATIONS.clear()
    disk = _confirmed_session()
    fake_sess = _wire_peripheral_no_engine_pin(monkeypatch, disk_session=disk)
    _counting_get_engine(monkeypatch)
    blocks: list[bool] = []

    def _never_confirmed(**kw):
        blocks.append(bool(kw.get("block_snapshot_current")))
        return {"ok": True, "skipped": False, "confirmed": False, "actual_exchange_writes": 0}

    monkeypatch.setattr(
        "research_charts.hlm_central_post_fill_reconcile_v1.reconcile_after_worker_fills",
        _never_confirmed,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_real_worker_bridge_v1.persist_real_session_patch",
        lambda *a, **k: disk,
    )
    for _ in range(2):
        process_real_worker_tick(
            symbol=_SYM,
            live_setup_id=_SID,
            setup_id=_BASE,
            executor=fake_sess.executor,
            observe_only=False,
            open_orders=[],
        )
    assert all(blocks)
    assert _SYM not in str(_STARTUP_AUTHORITY_GENERATIONS)


def test_trade_generation_change_no_seed(lifetime_env, monkeypatch) -> None:
    from research_charts.hlm_live_real_worker_bridge_v1 import (
        _STARTUP_AUTHORITY_GENERATIONS,
        _startup_authority_owner_key,
        process_real_worker_tick,
    )

    _STARTUP_AUTHORITY_GENERATIONS.clear()
    key = _startup_authority_owner_key(_SYM, _SID)
    _STARTUP_AUTHORITY_GENERATIONS[key] = _TG
    disk = _confirmed_session(tg=_TG + 1)
    fake_sess = _wire_peripheral_no_engine_pin(monkeypatch, disk_session=disk)
    _counting_get_engine(monkeypatch)
    meta: list[bool] = []

    def _wrap(**kw):
        meta.append(bool(kw.get("block_snapshot_current")))
        return {"ok": True, "skipped": False, "confirmed": True, "actual_exchange_writes": 0}

    monkeypatch.setattr("research_charts.hlm_central_post_fill_reconcile_v1.reconcile_after_worker_fills", _wrap)
    monkeypatch.setattr(
        "research_charts.hlm_live_real_worker_bridge_v1.persist_real_session_patch",
        lambda *a, **k: disk,
    )
    process_real_worker_tick(
        symbol=_SYM,
        live_setup_id=_SID,
        setup_id=_BASE,
        executor=fake_sess.executor,
        observe_only=False,
        open_orders=[],
    )
    assert meta[0] is True
    assert _STARTUP_AUTHORITY_GENERATIONS.get(key) == _TG + 1


def test_tg_none_no_owner_write(lifetime_env, monkeypatch) -> None:
    from research_charts.hlm_live_real_worker_bridge_v1 import (
        _STARTUP_AUTHORITY_GENERATIONS,
        process_real_worker_tick,
    )

    _STARTUP_AUTHORITY_GENERATIONS.clear()
    disk = _confirmed_session(tg=None)
    fake_sess = _wire_peripheral_no_engine_pin(monkeypatch, disk_session=disk)
    _counting_get_engine(monkeypatch)

    monkeypatch.setattr(
        "research_charts.hlm_central_post_fill_reconcile_v1.reconcile_after_worker_fills",
        lambda **kw: {"ok": True, "skipped": False, "confirmed": True, "actual_exchange_writes": 0},
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_real_worker_bridge_v1.persist_real_session_patch",
        lambda *a, **k: disk,
    )
    process_real_worker_tick(
        symbol=_SYM,
        live_setup_id=_SID,
        setup_id=_BASE,
        executor=fake_sess.executor,
        observe_only=False,
        open_orders=[],
    )
    assert not _STARTUP_AUTHORITY_GENERATIONS


def test_process_restart_clears_owner(lifetime_env, monkeypatch) -> None:
    from research_charts import hlm_central_post_fill_reconcile_v1 as pfr
    from research_charts.hlm_live_real_worker_bridge_v1 import (
        _STARTUP_AUTHORITY_GENERATIONS,
        _startup_authority_owner_key,
        process_real_worker_tick,
    )
    from research_charts.hlm_reconciliation_runtime_shim_v1 import _wire_reconciliation_runtime_ports

    _wire_reconciliation_runtime_ports()
    _STARTUP_AUTHORITY_GENERATIONS.clear()
    disk = _confirmed_session()
    fake_sess = _wire_peripheral_no_engine_pin(monkeypatch, disk_session=disk)
    key = _startup_authority_owner_key(_SYM, _SID)
    _STARTUP_AUTHORITY_GENERATIONS[key] = _TG
    meta: list[bool] = []

    def _wrap(**kw):
        meta.append(bool(kw.get("block_snapshot_current")))
        if kw.get("block_snapshot_current"):
            return {"ok": True, "skipped": False, "confirmed": True, "actual_exchange_writes": 0}
        return {"ok": True, "skipped": True, "reason": "snapshot_current", "actual_exchange_writes": 0}

    monkeypatch.setattr(pfr, "reconcile_after_worker_fills", _wrap)
    monkeypatch.setattr(
        "research_charts.hlm_live_real_worker_bridge_v1.persist_real_session_patch",
        lambda *a, **k: disk,
    )
    _STARTUP_AUTHORITY_GENERATIONS.clear()
    process_real_worker_tick(
        symbol=_SYM,
        live_setup_id=_SID,
        setup_id=_BASE,
        executor=fake_sess.executor,
        observe_only=False,
        open_orders=[],
    )
    assert meta[0] is True


def test_retire_clears_engine_field_and_owner_mismatch(lifetime_env, monkeypatch) -> None:
    from research_charts.hlm_live_real_worker_bridge_v1 import (
        _STARTUP_AUTHORITY_GENERATIONS,
        _startup_authority_owner_key,
        get_engine,
    )
    from research_charts.hlm_worker_engine_v1 import HlmWorkerEngine

    key = _startup_authority_owner_key(_SYM, _SID)
    _STARTUP_AUTHORITY_GENERATIONS[key] = _TG
    engine = HlmWorkerEngine()
    st = engine.ensure_setup(_SYM, _BASE)
    st.startup_authority_established_generation = _TG
    engine.retire_setup_trade_state(st, trade_generation=_TG + 1, reason="test")
    assert st.startup_authority_established_generation is None
    engine2 = get_engine(symbol=_SYM, setup_id=_SID)
    st2 = engine2.ensure_setup(_SYM, _BASE)
    from research_charts.hlm_live_real_worker_bridge_v1 import _sync_process_startup_authority_owner

    _sync_process_startup_authority_owner(
        symbol=_SYM,
        live_setup_id=_SID,
        st=st2,
        tick_trade_generation=_TG + 1,
    )
    assert st2.startup_authority_established_generation is None
    assert key not in _STARTUP_AUTHORITY_GENERATIONS


def test_fresh_engine_reload_reads_updated_disk_ledger(lifetime_env, monkeypatch) -> None:
    from research_charts.hlm_live_real_worker_bridge_v1 import get_engine
    from research_charts.hlm_setup_ledger_v1 import HlmSetupFill
    from research_charts.hlm_worker_engine_v1 import HlmWorkerEngine

    e1 = get_engine(symbol=_SYM, setup_id=_SID)
    st1 = e1.ensure_setup(_SYM, _BASE)
    assert st1.accounting is not None
    assert st1.accounting.fill_count == 0

    engine = HlmWorkerEngine()
    st = engine.ensure_setup(_SYM, _BASE)
    st.fills = [
        HlmSetupFill(
            hedge_setup_id=_BASE,
            symbol=_SYM,
            execution_id="exec-tg53-disk-reload",
            order_id="ord-1",
            order_link_id=None,
            timestamp="2026-01-01T00:00:00Z",
            side="Buy",
            position_idx=1,
            action="long_entry",
            qty=Decimal("200"),
            fill_price=Decimal("0.1"),
            fee=None,
            fee_currency="USDT",
            data_source="WORKER",
        )
    ]
    st.accounting = _accounting()
    st.recorded_trade_generation = _TG
    engine._persist_fills(st)

    e2 = get_engine(symbol=_SYM, setup_id=_SID)
    st2 = e2.ensure_setup(_SYM, _BASE)
    assert e2 is not e1
    assert st2 is not st1
    assert len(st2.fills) == 1
    assert st2.fills[0].execution_id == "exec-tg53-disk-reload"


def test_pa_latch_blocks_despite_seeded_owner(lifetime_env, monkeypatch) -> None:
    from research_charts.hlm_live_real_worker_bridge_v1 import (
        _STARTUP_AUTHORITY_GENERATIONS,
        _startup_authority_owner_key,
        process_real_worker_tick,
    )

    key = _startup_authority_owner_key(_SYM, _SID)
    _STARTUP_AUTHORITY_GENERATIONS[key] = _TG
    disk = _confirmed_session()
    fake_sess = _wire_peripheral_no_engine_pin(monkeypatch, disk_session=disk)
    _counting_get_engine(monkeypatch)

    monkeypatch.setattr(
        "research_charts.hlm_worker_execution_fault_v1.unresolved_pa_persist_fault_for_setup",
        lambda **kw: {"stage": "position_authority_persist_durable_block", "live_setup_id": _SID},
    )
    blocks: list[bool] = []

    def _wrap(**kw):
        blocks.append(bool(kw.get("block_snapshot_current")))
        return {"ok": True, "skipped": False, "confirmed": True, "actual_exchange_writes": 0}

    monkeypatch.setattr("research_charts.hlm_central_post_fill_reconcile_v1.reconcile_after_worker_fills", _wrap)
    monkeypatch.setattr(
        "research_charts.hlm_live_real_worker_bridge_v1.persist_real_session_patch",
        lambda *a, **k: disk,
    )
    process_real_worker_tick(
        symbol=_SYM,
        live_setup_id=_SID,
        setup_id=_BASE,
        executor=fake_sess.executor,
        observe_only=False,
        open_orders=[],
    )
    assert blocks[0] is True