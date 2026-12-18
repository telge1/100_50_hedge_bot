"""Production-shaped REAL START — clean-start ordering, persist race, worker sync recovery."""

from __future__ import annotations

import json
from decimal import Decimal

import pytest

from research_charts.hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
from research_charts.hlm_live_exchange_snapshot_v1 import fixture_snapshot
from research_charts.hlm_live_flat_position_reconcile_v1 import FLAT_RECONCILE_STATUS
from research_charts.hlm_live_real_clean_start_v1 import clean_start_worker_sync_unresolved
from research_charts.hlm_live_real_execution_v1 import HlmLiveRealExecutor
from research_charts.hlm_live_real_session_v1 import HlmLiveRealSession
from research_charts.hlm_live_real_store_v1 import load_real_session, save_real_session
from research_charts.hlm_live_store_v1 import save_preview
from research_charts.hlm_setup_actions_v1 import MAIN_LONG_OPEN, MAIN_SHORT_OPEN
from research_charts.hlm_worker_engine_v1 import HlmWorkerEngine
from research_charts.tests.test_hlm_clean_start_worker_generation_full_backend_lifecycle_v1 import (
    _preview,
    _Tg14OM,
)

_SYM = "DOGEUSDT"
_PRIMARY_QTY = "500"
_DOGE_META = {"symbol": _SYM, "tick_size": "0.00001", "qty_step": "1", "min_order_qty": "1", "price_scale": 5}
_SESSION_TG = 21
_LEDGER_TG = 25


def _exchange_write_posts(om: _Tg14OM) -> list[tuple[str, dict]]:
    return [(p, b) for p, b in om.posts if "/order/" in p or "/position/" in p]


@pytest.fixture(autouse=True)
def _orch_persistence_ports():
    from research_charts.hlm_persistence_runtime_shim_v1 import _wire_persistence_runtime_ports

    _wire_persistence_runtime_ports()


@pytest.fixture(autouse=True)
def _orch_case_isolation(monkeypatch):
    monkeypatch.delenv("HLM_FORBID_LIVE_EXCHANGE_WRITES", raising=False)
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setattr(
        "research_charts.hlm_instrument_precision_v1.get_instrument_meta",
        lambda sym, allow_fetch=True: dict(_DOGE_META),
    )
    monkeypatch.setattr(
        "fixed_cycle_hedge_bot.hlm_symbol_execution_guard_v1.write_guard_symbol",
        lambda **kw: {"ok": True, "symbol": _SYM, "live_armed": True},
    )
    monkeypatch.setattr(
        "hlm.execution.real_executor.blocked_by_exchange_write_guard",
        lambda _op: None,
    )


@pytest.fixture(params=("long_primary", "short_primary"), ids=("long_primary", "short_primary"))
def start_orchestration_env(tmp_path, monkeypatch, request):
    from research_charts.hlm_execution_runtime_shim_v1 import _wire_execution_runtime_ports
    from research_charts.hlm_reconciliation_runtime_shim_v1 import _wire_reconciliation_runtime_ports
    from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
    from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache

    direction = request.param
    paths = apply_hlm_test_isolation(monkeypatch, tmp_path / f"start-orch-{direction}")
    _wire_reconciliation_runtime_ports()
    _wire_execution_runtime_ports()
    worker_dir = paths["ud"] / "hlm_worker"
    worker_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr("research_charts.hlm_worker_status_v1.worker_data_dir", lambda: worker_dir)
    monkeypatch.setattr("research_charts.hlm_worker_engine_v1.save_worker_status", lambda *a, **k: None)
    for key, val in {
        "HLM_LIVE_REAL_WRITES": "1",
        "HLM_LIVE_USER_REAL_ARMED": "1",
        "HLM_TRADE_COORDINATOR_ENFORCEMENT": "0",
        "HLM_ALLOW_STATE_WRITES": "1",
        "HLM_DEV_MODE": "1",
        "HLM_LIVE_PREVIEW_ENABLED": "1",
    }.items():
        monkeypatch.setenv(key, val)
    clear_instrument_cache_for_tests()
    prime_instrument_cache(_SYM, _DOGE_META)
    monkeypatch.setattr(
        "research_charts.hlm_live_order_terminal_v1.resolve_order_terminal",
        lambda *a, **k: {"ok": True, "terminal_confirmed": True, "status": "Filled"},
    )
    monkeypatch.setattr(
        "research_charts.hlm_private_ws_service_v1.private_ws_entry_gate",
        lambda *a, **k: {"ok": True},
    )
    base = f"hlm-start-orch-{direction[:5]}"
    sid = f"{base}-live"
    ledger_path = worker_dir / f"ledger_{base}.json"
    ledger_path.write_text(
        json.dumps(
            {
                "setup_id": base,
                "symbol": _SYM,
                "trade_generation": _LEDGER_TG,
                "fills": [
                    {
                        "execution_id": "hist-fill-orch",
                        "order_link_id": f"{base}|live-entry|tg{_LEDGER_TG}",
                        "action": MAIN_LONG_OPEN if direction == "long_primary" else MAIN_SHORT_OPEN,
                        "side": "Buy" if direction == "long_primary" else "Sell",
                        "positionIdx": 1 if direction == "long_primary" else 2,
                        "qty": _PRIMARY_QTY,
                        "fill_price": "0.12",
                        "timestamp": "2026-12-15T15:00:00Z",
                        "data_source": "WORKER",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    def _registry_snapshot() -> dict:
        return {"symbol_setups": {_SYM: base}}

    monkeypatch.setattr("research_charts.hlm_worker_engine_v1.registry_snapshot", _registry_snapshot)
    monkeypatch.setattr("research_charts.hlm_setup_registry_v1.registry_snapshot", _registry_snapshot)

    flat = {
        "symbol": _SYM,
        "live_setup_id": sid,
        "state_revision": 12,
        "trade_generation": _SESSION_TG,
        "entry_submit_status": FLAT_RECONCILE_STATUS,
        "real_session_active": False,
        "pending_entry_session_active": False,
        "primary_side": "long" if direction == "long_primary" else "short",
        "order_map": {},
    }
    save_real_session(flat, root=paths["real_exec"])

    preview = _preview(trade_generation=_SESSION_TG)
    preview["live_setup_id"] = sid
    preview["revision"] = 8
    preview["execution_locked"] = True
    preview["sync_state"] = {"status": "SYNCED", "reasons": []}
    preview["exchange_snapshot_ref"] = {
        "variant": "A",
        "long_qty": "0",
        "short_qty": "0",
        "open_orders": [],
        "last_price": "0.04850",
    }
    strat = dict(preview.get("strategy") or {})
    strat["entry_type"] = "Market"
    strat["planned_long_qty"] = _PRIMARY_QTY
    if direction == "short_primary":
        strat["primary_side"] = "short"
        preview["primary_side"] = "short"
    preview["strategy"] = strat
    save_preview(preview, root=paths["preview"])

    om = _Tg14OM()
    ex = HlmLiveRealExecutor(order_manager=om)
    yield {
        "paths": paths,
        "base": base,
        "sid": sid,
        "direction": direction,
        "om": om,
        "executor": ex,
        "worker_dir": worker_dir,
        "ledger_path": ledger_path,
    }


def _run_execute_start(env: dict, *, monkeypatch=None) -> dict:
    sess = HlmLiveRealSession.open(_SYM, env["sid"], preview_root=env["paths"]["preview"])
    sess.executor = env["executor"]
    om: _Tg14OM = env["om"]
    om._long = Decimal("0")
    om._short = Decimal("0")

    snap = fixture_snapshot(
        symbol=_SYM,
        variant="A",
        long_qty=Decimal("0"),
        short_qty=Decimal("0"),
        planned_q0=Decimal(_PRIMARY_QTY),
    )

    import research_charts.hlm_live_real_session_v1 as rs_mod

    orig = rs_mod.HlmLiveRealSession.reconcile_exchange_snapshot
    rs_mod.HlmLiveRealSession.reconcile_exchange_snapshot = lambda self: snap
    try:
        out = sess.execute_start(
            body={
                "user_confirmed_real_start": True,
                "correlation_id": f"start-orch-{env['direction']}",
            }
        )
    finally:
        rs_mod.HlmLiveRealSession.reconcile_exchange_snapshot = orig
    return out


def test_execute_start_persist_race_blocks_without_worker_ledger_mutation(start_orchestration_env, monkeypatch) -> None:
    env = start_orchestration_env
    om = env["om"]
    ledger_before = json.loads(env["ledger_path"].read_text(encoding="utf-8"))
    race_tg = int(load_real_session(_SYM, env["sid"], root=env["paths"]["real_exec"])["trade_generation"])

    import research_charts.hlm_live_real_store_v1 as store_mod

    real_mutate = store_mod.mutate_real_session
    injected = {"done": False}

    def _mutate_with_race(sym, sid, mutator, **kw):
        def wrapped(doc: dict) -> None:
            if not injected["done"]:
                injected["done"] = True
                doc["order_map"] = {
                    LIVE_ENTRY_REF: {"order_id": "concurrent-race", "exchange_status": "New"}
                }
            mutator(doc)

        return real_mutate(sym, sid, wrapped, **kw)

    monkeypatch.setattr(store_mod, "mutate_real_session", _mutate_with_race)

    out = _run_execute_start(env)
    assert out.get("blocked") is True
    assert out.get("reason") == "concurrent_active_execution_on_disk"
    assert out.get("actual_exchange_writes") == 0
    assert not _exchange_write_posts(om)

    on_disk = load_real_session(_SYM, env["sid"], root=env["paths"]["real_exec"]) or {}
    assert int(on_disk.get("trade_generation") or 0) == race_tg
    assert on_disk.get("order_map") in (None, {})

    ledger_after = json.loads(env["ledger_path"].read_text(encoding="utf-8"))
    assert len(ledger_after.get("fills") or []) == len(ledger_before.get("fills") or [])
    assert ledger_after.get("trade_generation") == ledger_before.get("trade_generation")

    st = HlmWorkerEngine().ensure_setup(_SYM, env["base"])
    assert len(st.fills) == 1


def test_execute_start_post_persist_worker_sync_failure_then_retry(start_orchestration_env, monkeypatch) -> None:
    env = start_orchestration_env
    om = env["om"]
    monkeypatch.setattr(
        "research_charts.hlm_worker_engine_v1.worker_accounting_safe_to_retire",
        lambda *a, **k: False,
    )

    out_fail = _run_execute_start(env)
    assert out_fail.get("blocked") is True
    assert out_fail.get("stage") == "clean_start_worker_sync"
    assert out_fail.get("clean_start_worker_sync_unresolved") is True
    assert not _exchange_write_posts(om)

    on_disk = load_real_session(_SYM, env["sid"], root=env["paths"]["real_exec"]) or {}
    assert clean_start_worker_sync_unresolved(on_disk)
    first_tg = int(on_disk.get("trade_generation") or 0)
    assert first_tg >= _SESSION_TG

    ledger_mid = json.loads(env["ledger_path"].read_text(encoding="utf-8"))
    assert len(ledger_mid.get("fills") or []) == 1

    monkeypatch.setattr(
        "research_charts.hlm_worker_engine_v1.worker_accounting_safe_to_retire",
        lambda *a, **k: True,
    )
    out_retry = _run_execute_start(env)
    assert out_retry.get("reason") != "clean_start_worker_sync_unresolved"
    assert _exchange_write_posts(om), out_retry

    on_disk_after = load_real_session(_SYM, env["sid"], root=env["paths"]["real_exec"]) or {}
    assert not clean_start_worker_sync_unresolved(on_disk_after)
    assert int(on_disk_after.get("trade_generation") or 0) >= first_tg

    st = HlmWorkerEngine().ensure_setup(_SYM, env["base"])
    assert not st.fills


def test_execute_start_successful_clean_start_cycle(start_orchestration_env) -> None:
    env = start_orchestration_env
    om = env["om"]
    out = _run_execute_start(env)
    assert out.get("blocked") is not True, out
    assert _exchange_write_posts(om)
    on_disk = load_real_session(_SYM, env["sid"], root=env["paths"]["real_exec"]) or {}
    assert not clean_start_worker_sync_unresolved(on_disk)
    st = HlmWorkerEngine().ensure_setup(_SYM, env["base"])
    assert not st.fills