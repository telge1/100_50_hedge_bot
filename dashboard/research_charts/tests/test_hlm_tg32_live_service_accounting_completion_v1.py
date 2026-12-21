"""TG32 — live_real_state full path: worker_state flat + accounting-pending worker tick (B1)."""

from __future__ import annotations

import sys
from contextlib import contextmanager
from decimal import Decimal
from pathlib import Path

import pytest

DASHBOARD_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(DASHBOARD_ROOT))
sys.path.insert(0, str(DASHBOARD_ROOT / "research_charts" / "scripts"))

from research_charts.hlm_flat_accounting_recovery_v1 import session_accounting_recovery_pending
from research_charts.hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
from research_charts.hlm_live_real_worker_bridge_v1 import get_engine
from research_charts.hlm_live_real_store_v1 import save_real_session
from research_charts.hlm_order_authority_v1 import clear_order_authority_store
from research_charts.hlm_position_authority_v1 import clear_position_authority_store
from research_charts.hlm_setup_actions_v1 import HEDGE_OPEN_50, MAIN_LONG_OPEN
from research_charts.hlm_setup_ledger_v1 import HlmSetupFill, replay_ledger
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from research_charts.hlm_worker_execution_accounting_recovery_v1 import clear_recovery_cooldown_for_tests
from research_charts.hlm_worker_external_position_closure_v1 import clear_external_closure_test_state

_SYM = "DOGEUSDT"
_LIVE = "hlm-dogeusdt-baee881d-live"
_SETUP = "hlm-dogeusdt-baee881d"
_TG = 32

_TG32_FLAT_POSITIONS = {
    "ok": True,
    "symbol": _SYM,
    "long": [{"symbol": _SYM, "positionIdx": 1, "size": "0", "avgPrice": "0"}],
    "short": [{"symbol": _SYM, "positionIdx": 2, "size": "0", "avgPrice": "0"}],
    "source": "bybit_position_list",
    "order_writes_disabled": True,
}

_TG32_EMPTY_ORDERS = {"ok": True, "symbol": _SYM, "orders": [], "order_writes_disabled": True}


def _stale_pa() -> dict:
    return {
        "symbol": _SYM,
        "live_setup_id": _LIVE,
        "trade_generation": _TG,
        "current_long_qty": "500",
        "current_short_qty": "250",
        "long_state": "CONFIRMED_ACTIVE",
        "short_state": "CONFIRMED_ACTIVE",
        "freshness": "fresh",
        "source": "rest_position_snapshot",
    }


def _session() -> dict:
    return {
        "symbol": _SYM,
        "live_setup_id": _LIVE,
        "trade_generation": _TG,
        "entry_order_link_generation": 16,
        "real_session_active": True,
        "entry_submit_status": "ORDER_CONFIRMED",
        "position_authority": _stale_pa(),
        "order_map": {
            LIVE_ENTRY_REF: {
                "order_id": "9ecca463-0ba9-411e-9acb-157b0484ffd0",
                "order_link_id": "h:bb600d70:93a63ce0:g16",
                "confirmed_limit_price": "0.0498",
            },
        },
        "hedge_lifecycle_p1hfg": {"hedge_state": "HEDGE_FILLED", "first_tp_done": True},
    }


def _seed_ledger(st: object) -> None:
    st.recorded_trade_generation = _TG
    st.fills = [
        HlmSetupFill(
            hedge_setup_id=_SETUP,
            symbol=_SYM,
            execution_id="9c60b0d1-f93b-5ff9-aefa-aa364a896694",
            order_id="9ecca463-0ba9-411e-9acb-157b0484ffd0",
            order_link_id="h:bb600d70:93a63ce0:g16",
            timestamp="1797792884025",
            side="Buy",
            position_idx=1,
            action=MAIN_LONG_OPEN,
            qty=Decimal("500"),
            fill_price=Decimal("0.0498"),
            fee=Decimal("0.013695"),
            fee_currency="USDT",
            data_source="WORKER",
        ),
        HlmSetupFill(
            hedge_setup_id=_SETUP,
            symbol=_SYM,
            execution_id="636cec9a-78f8-5d46-9eb6-ecfb4c92efda",
            order_id="188c7bdd-cbfd-4e70-ba4a-714c45dabfd2",
            order_link_id="h:bb600d70:d13c7aa6:g32",
            timestamp="1797792939508",
            side="Sell",
            position_idx=2,
            action=HEDGE_OPEN_50,
            qty=Decimal("250"),
            fill_price=Decimal("0.04975"),
            fee=Decimal("0.00684063"),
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
    monkeypatch.setattr("research_charts.hlm_live_service_v1.require_live_preview_enabled", lambda: None)
    monkeypatch.setattr("research_charts.hlm_live_state_coalesce_v1.begin_full_state", lambda *_a, **_k: True)
    monkeypatch.setattr("research_charts.hlm_live_state_coalesce_v1.end_full_state", lambda *_a, **_k: None)
    monkeypatch.setattr("research_charts.hlm_live_state_coalesce_v1.full_state_inflight", lambda *_a, **_k: False)

    yield {"iso": iso, "rest": {"positions": 0, "open_orders": 0}}
    clear_external_closure_test_state()
    clear_recovery_cooldown_for_tests()


def test_live_real_state_full_flat_pending_owns_session_and_runs_worker_tick(env, monkeypatch):
    from research_charts.hlm_live_service_v1 import live_real_state

    calls = env["rest"]

    def _pos(sym: str) -> dict:
        calls["positions"] += 1
        return dict(_TG32_FLAT_POSITIONS)

    def _oo(sym: str) -> dict:
        calls["open_orders"] += 1
        return dict(_TG32_EMPTY_ORDERS)

    monkeypatch.setattr("research_charts.hlm_bybit_readonly_v1.fetch_positions", _pos)
    monkeypatch.setattr("research_charts.hlm_bybit_readonly_v1.fetch_open_orders", _oo)

    from research_charts.hlm_live_store_v1 import save_preview

    sess = _session()
    exec_root = env["iso"]["real_exec"]
    preview_root = env["iso"]["preview"]
    save_preview(
        {
            "symbol": _SYM,
            "live_setup_id": _LIVE,
            "revision": 1,
            "lines": [],
        },
        root=preview_root,
    )
    save_real_session(sess, root=exec_root)
    engine = get_engine(symbol=_SYM, setup_id=_LIVE)
    st = engine.ensure_setup(_SYM, _SETUP)
    _seed_ledger(st)
    engine._persist_fills(st)
    tg0 = int(sess["trade_generation"])

    tick_calls: list[dict] = []

    def _capture_tick(*, symbol, live_setup_id, **kw):
        tick_calls.append({"symbol": symbol, "live_setup_id": live_setup_id, **kw})
        return {
            "ok": True,
            "flat_accounting_recovery": {"accounting_recovery_pending": True},
            "worker_skipped_dependent": True,
            "actual_exchange_writes": 0,
        }

    monkeypatch.setattr(
        "research_charts.hlm_live_real_worker_bridge_v1.process_real_worker_tick",
        _capture_tick,
    )

    out = live_real_state(
        {
            "symbol": _SYM,
            "live_setup_id": _LIVE,
            "full_state": True,
            "reconcile": True,
        }
    )

    flat = out.get("flat_position_reconcile") or {}
    assert flat.get("accounting_recovery_pending")
    assert out.get("hlm_session_owned") is True
    assert out.get("real_session_active") is False
    sess_after = out.get("session") or {}
    assert session_accounting_recovery_pending(sess_after)
    assert int(sess_after.get("trade_generation") or 0) == tg0
    assert tick_calls, "worker tick must run while accounting recovery pending"
    assert out.get("worker_tick")
    assert calls["positions"] >= 1
    assert calls["open_orders"] >= 1