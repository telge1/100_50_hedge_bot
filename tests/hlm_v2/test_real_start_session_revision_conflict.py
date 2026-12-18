"""REAL START session revision conflict — production-shaped execute_start regression."""

from __future__ import annotations

import json
from decimal import Decimal
import pytest

from research_charts.hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
from research_charts.hlm_live_exchange_snapshot_v1 import fixture_snapshot
from research_charts.hlm_live_flat_position_reconcile_v1 import FLAT_RECONCILE_STATUS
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
_STATE_REV = 54
_SESSION_TG = 3
_LEDGER_TG = 25


@pytest.fixture(autouse=True)
def _revision_persistence_ports():
    from research_charts.hlm_persistence_runtime_shim_v1 import _wire_persistence_runtime_ports

    _wire_persistence_runtime_ports()


@pytest.fixture(autouse=True)
def _revision_case_isolation(monkeypatch):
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
def start_revision_env(tmp_path, monkeypatch, request):
    from research_charts.hlm_execution_runtime_shim_v1 import _wire_execution_runtime_ports
    from research_charts.hlm_reconciliation_runtime_shim_v1 import _wire_reconciliation_runtime_ports
    from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
    from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache

    direction = request.param
    paths = apply_hlm_test_isolation(monkeypatch, tmp_path / f"start-rev-{direction}")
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
    base = f"hlm-start-rev-{direction[:5]}"
    sid = f"{base}-live"
    worker_dir.joinpath(f"ledger_{base}.json").write_text(
        json.dumps(
            {
                "setup_id": base,
                "symbol": _SYM,
                "trade_generation": _LEDGER_TG,
                "fills": [
                    {
                        "execution_id": "hist-fill",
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
        "state_revision": _STATE_REV,
        "trade_generation": _SESSION_TG,
        "entry_submit_status": FLAT_RECONCILE_STATUS,
        "entry_order_link_generation": 1,
        "real_session_active": False,
        "pending_entry_session_active": False,
        "primary_side": "long" if direction == "long_primary" else "short",
        "operator_annotation": "preserve_concurrent_field",
        "order_map": {
            LIVE_ENTRY_REF: {
                "order_id": "stale-oid",
                "order_link_id": "stale-link",
                "exchange_status": "Filled",
            }
        },
        "confirmed_position_snapshot": {
            "schema": "hlm_confirmed_position_snapshot_v1",
            "status": "confirmed",
            "trade_generation": _SESSION_TG,
            "long_qty": "0",
            "short_qty": "0",
            "rest_confirmation_seq": 1,
        },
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
    }


def _run_execute_start(env: dict) -> dict:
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

    def _reconcile_exchange_snapshot(self, **_kw):
        return snap

    import research_charts.hlm_live_real_session_v1 as rs_mod

    orig = rs_mod.HlmLiveRealSession.reconcile_exchange_snapshot
    rs_mod.HlmLiveRealSession.reconcile_exchange_snapshot = lambda self: snap
    try:
        out = sess.execute_start(
            body={
                "user_confirmed_real_start": True,
                "correlation_id": f"start-rev-{env['direction']}",
            }
        )
    finally:
        rs_mod.HlmLiveRealSession.reconcile_exchange_snapshot = orig
    return out


def test_execute_start_survives_worker_tg_sync_revision_bump(start_revision_env) -> None:
    env = start_revision_env
    out = _run_execute_start(env)
    assert out.get("reason") != "session_revision_stale", out
    assert "stale session revision" not in str(out).lower()

    on_disk = load_real_session(_SYM, env["sid"], root=env["paths"]["real_exec"]) or {}
    assert int(on_disk.get("state_revision") or 0) > _STATE_REV
    assert on_disk.get("operator_annotation") == "preserve_concurrent_field"
    assert not on_disk.get("confirmed_position_snapshot")

    st = HlmWorkerEngine().ensure_setup(_SYM, env["base"])
    assert int(st.recorded_trade_generation or 0) >= int(on_disk.get("trade_generation") or 0)
    assert not st.fills

    entry_posts = [b for p, b in env["om"].posts if p.endswith("/order/create") and b.get("side") == "Buy"]
    assert entry_posts, json.dumps(out, default=str)[:3000]
    assert out.get("entry_submit_status") in ("ORDER_CONFIRMED", "EXCHANGE_ACCEPTED") or out.get("ok") is True
    assert (on_disk.get("order_map") or {}).get(LIVE_ENTRY_REF)


def test_persist_monotonic_failure_blocks_start(monkeypatch, start_revision_env) -> None:
    env = start_revision_env
    monkeypatch.setattr(
        "research_charts.hlm_worker_engine_v1.persist_monotonic_session_trade_generation",
        lambda *a, **k: {"ok": False, "reason": "session_trade_generation_persist_failed"},
    )
    out = _run_execute_start(env)
    assert out.get("blocked") is True
    assert out.get("stage") == "clean_start_worker_sync"
    assert out.get("clean_start_worker_sync_unresolved") is True
    entry_posts = [p for p, _ in env["om"].posts if p.endswith("/order/create")]
    assert not entry_posts