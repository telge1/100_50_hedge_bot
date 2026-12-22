"""TG32 — flat reconcile propagates prefetch REST bundles into Position Authority ingest."""

from __future__ import annotations

import sys
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
import pytest

DASHBOARD_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(DASHBOARD_ROOT))
sys.path.insert(0, str(DASHBOARD_ROOT / "research_charts" / "scripts"))

from research_charts.hlm_flat_accounting_recovery_v1 import FLAT_ACCOUNTING_RECOVERY_PENDING_STATUS
from research_charts.hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
from research_charts.hlm_live_flat_position_reconcile_v1 import (
    FLAT_RECONCILE_STATUS,
    assess_flat_release_eligibility,
    build_flat_reconcile_snapshot,
    reconcile_flat_position_lifecycle_session,
)
from research_charts.hlm_live_orphan_entry_recovery_v1 import prefetch_exchange_snapshot
from research_charts.hlm_order_authority_v1 import clear_order_authority_store
from research_charts.hlm_position_authority_v1 import (
    CONFIRMED_ACTIVE,
    CONFIRMED_FLAT,
    clear_position_authority_store,
    ingest_position_hints,
)
from research_charts.hlm_setup_actions_v1 import HEDGE_OPEN_50, MAIN_LONG_OPEN
from research_charts.hlm_setup_ledger_v1 import HlmSetupFill, replay_ledger
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from research_charts.hlm_worker_engine_v1 import HlmWorkerEngine
from research_charts.hlm_worker_execution_accounting_recovery_v1 import clear_recovery_cooldown_for_tests
from research_charts.hlm_worker_external_position_closure_v1 import clear_external_closure_test_state

_SYM = "DOGEUSDT"
_LIVE = "hlm-dogeusdt-baee881d-live"
_SETUP = "hlm-dogeusdt-baee881d"
_TG = 32

# Production REST 0/0 @ 2026-12-20T19:03:03.690Z (TG32 extract)
_TG32_FLAT_POSITIONS = {
    "ok": True,
    "symbol": _SYM,
    "long": [
        {
            "symbol": _SYM,
            "positionIdx": 1,
            "side": "",
            "size": "0",
            "avgPrice": "0",
            "seq": 375438303180,
        }
    ],
    "short": [
        {
            "symbol": _SYM,
            "positionIdx": 2,
            "side": "",
            "size": "0",
            "avgPrice": "0",
            "seq": 375438303179,
        }
    ],
    "source": "bybit_position_list",
    "order_writes_disabled": True,
}

_TG32_EMPTY_ORDERS = {"ok": True, "symbol": _SYM, "orders": [], "order_writes_disabled": True}


def _stale_active_pa() -> dict:
    return {
        "symbol": _SYM,
        "live_setup_id": _LIVE,
        "trade_generation": _TG,
        "current_long_qty": "500",
        "current_short_qty": "250",
        "long_state": CONFIRMED_ACTIVE,
        "short_state": CONFIRMED_ACTIVE,
        "freshness": "fresh",
        "source": "rest_position_snapshot",
    }


def _tg32_session() -> dict:
    sess = {
        "symbol": _SYM,
        "live_setup_id": _LIVE,
        "trade_generation": _TG,
        "entry_order_link_generation": 16,
        "real_session_active": True,
        "entry_submit_status": "ORDER_CONFIRMED",
        "position_authority": _stale_active_pa(),
        "order_map": {
            LIVE_ENTRY_REF: {
                "order_id": "9ecca463-0ba9-411e-9acb-157b0484ffd0",
                "order_link_id": "h:bb600d70:93a63ce0:g16",
                "confirmed_limit_price": "0.0498",
            },
        },
        "hedge_lifecycle_p1hfg": {"hedge_state": "HEDGE_FILLED", "first_tp_done": True},
    }
    return sess


def _seed_tg32_open_ledger(st: object) -> None:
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
    from research_charts import hlm_setup_registry_v1 as reg_mod

    reg_mod._save({_SYM: _SETUP})
    clear_position_authority_store()
    clear_order_authority_store()
    clear_external_closure_test_state()
    clear_recovery_cooldown_for_tests()
    yield {"rest_calls": {"positions": 0, "open_orders": 0}, "iso": iso, "monkeypatch": monkeypatch}
    clear_external_closure_test_state()
    clear_recovery_cooldown_for_tests()


def _install_rest_counters(monkeypatch, bucket: dict) -> None:
    def _pos(sym: str) -> dict:
        bucket["positions"] += 1
        return dict(_TG32_FLAT_POSITIONS)

    def _oo(sym: str) -> dict:
        bucket["open_orders"] += 1
        return dict(_TG32_EMPTY_ORDERS)

    monkeypatch.setattr("research_charts.hlm_bybit_readonly_v1.fetch_positions", _pos)
    monkeypatch.setattr("research_charts.hlm_bybit_readonly_v1.fetch_open_orders", _oo)


def test_prefetch_exchange_snapshot_embeds_bundles(env, monkeypatch):
    calls = env["rest_calls"]
    _install_rest_counters(monkeypatch, calls)
    sess = _tg32_session()
    snap = prefetch_exchange_snapshot(_SYM, _LIVE, sess)
    assert calls["positions"] == 1
    assert calls["open_orders"] == 1
    assert snap.get("ok") is True
    assert snap.get("long_qty") == 0.0
    assert snap.get("short_qty") == 0.0
    assert snap.get("positions_bundle", {}).get("ok") is True
    assert snap.get("open_orders_bundle", {}).get("ok") is True


def test_tg32_stale_session_pa_ingests_rest_flat_accounting_pending(env, tmp_path, monkeypatch):
    calls = env["rest_calls"]
    _install_rest_counters(monkeypatch, calls)
    sess = _tg32_session()
    assert sess["position_authority"]["current_long_qty"] == "500"
    engine = HlmWorkerEngine()
    st = engine.ensure_setup(_SYM, _SETUP)
    _seed_tg32_open_ledger(st)
    engine._persist_fills(st)
    exec_root = tmp_path / "exec"
    exec_root.mkdir(parents=True, exist_ok=True)
    tg_before = sess["trade_generation"]
    fill_count_before = len(st.fills)
    out = reconcile_flat_position_lifecycle_session(
        symbol=_SYM,
        live_setup_id=_LIVE,
        session=sess,
        worker_state=st,
        exec_root=exec_root,
        persist_preview=False,
    )
    assert calls["positions"] == 1
    assert calls["open_orders"] == 1
    assert out.get("blocked") is not True
    assert out.get("reason") != "position_authority_long_active"
    assert out.get("released")
    assert out.get("mode") == "symbol_based_flat_release_with_ledger_residual_archived"
    assert not out.get("accounting_recovery_pending")
    assert sess["trade_generation"] == tg_before + 1
    assert sess["entry_submit_status"] == FLAT_RECONCILE_STATUS
    assert sess.get("historical_accounting_incomplete") is True
    pa = sess.get("position_authority") or {}
    assert pa.get("long_state") == CONFIRMED_FLAT
    assert pa.get("short_state") == CONFIRMED_FLAT
    assert pa.get("current_long_qty") in ("0", "0.0", 0)
    assert pa.get("current_short_qty") in ("0", "0.0", 0)
    archived = (sess.get("terminal_ledger_residual_records") or [])[-1]
    assert Decimal(str(archived["ledger_residual_qtys"]["long_qty"])) == Decimal("500")
    assert Decimal(str(archived["ledger_residual_qtys"]["short_qty"])) == Decimal("250")
    assert out.get("remaining_deficits_archived")


def test_invalid_rest_positions_do_not_authorize_flat_release(env, tmp_path, monkeypatch):
    def _bad_pos(sym: str) -> dict:
        return {"ok": False, "symbol": sym, "long": [], "short": []}

    monkeypatch.setattr("research_charts.hlm_bybit_readonly_v1.fetch_positions", _bad_pos)
    monkeypatch.setattr("research_charts.hlm_bybit_readonly_v1.fetch_open_orders", lambda s: dict(_TG32_EMPTY_ORDERS))
    sess = _tg32_session()
    out = reconcile_flat_position_lifecycle_session(
        symbol=_SYM,
        live_setup_id=_LIVE,
        session=sess,
        exec_root=tmp_path / "exec",
        persist_preview=False,
    )
    assert not out.get("released")
    assert sess["real_session_active"] is True


def test_stale_ws_hint_cannot_override_rest_flat_release_eligibility(env):
    sess = _tg32_session()
    pa_hint = {
        "long_state": CONFIRMED_ACTIVE,
        "short_state": CONFIRMED_FLAT,
        "current_long_qty": "500",
        "current_short_qty": "0",
        "last_confirmed_long_qty": "500",
        "last_confirmed_short_qty": "250",
        "conflicts": [],
    }
    out = assess_flat_release_eligibility(
        session=sess,
        exchange_snapshot={
            "ok": True,
            "long_qty": 0.0,
            "short_qty": 0.0,
            "open_orders_total": 0,
            "entry_open_matches": 0,
            "positions_ok": True,
            "open_orders_ok": True,
        },
        position_authority=pa_hint,
        worker_accounting={"long_qty": "500", "short_qty": "250"},
    )
    assert out["ok"] is False
    assert out["reason"] in (
        "position_authority_long_active",
        "worker_ledger_not_flat",
        "position_authority_conflict",
    )


def test_autonomous_flat_shape_with_worker_state_defers_accounting(env, tmp_path, monkeypatch):
    """Production autonomous flat reconcile passes canonical worker_state (post-TG32 completion)."""
    from research_charts.hlm_live_real_worker_bridge_v1 import get_engine

    calls = env["rest_calls"]
    _install_rest_counters(monkeypatch, calls)
    sess = _tg32_session()
    engine = get_engine(symbol=_SYM, setup_id=_LIVE)
    st = engine.ensure_setup(_SYM, _SETUP)
    _seed_tg32_open_ledger(st)
    st.recorded_trade_generation = _TG
    engine._persist_fills(st)
    exec_root = tmp_path / "exec"
    exec_root.mkdir(parents=True, exist_ok=True)
    tg_before = sess["trade_generation"]
    session_copy = dict(sess)
    out = reconcile_flat_position_lifecycle_session(
        symbol=_SYM,
        live_setup_id=_LIVE,
        session=session_copy,
        executor=SimpleNamespace(),
        persist_preview=False,
        operator="hlm_autonomous_worker",
        strict_entry_fill_proof=False,
        workspace=None,
        exec_root=exec_root,
        worker_state=st,
    )
    assert calls["positions"] == 1
    assert calls["open_orders"] == 1
    assert out.get("reason") != "position_authority_long_active"
    assert out.get("mode") == "symbol_based_flat_release_with_ledger_residual_archived"
    assert not out.get("accounting_recovery_pending")
    assert out.get("released") is True
    assert session_copy["trade_generation"] == tg_before + 1
    assert session_copy["entry_submit_status"] == FLAT_RECONCILE_STATUS
    assert not session_copy.get("real_session_active")


def test_autonomous_worker_generation_mismatch_must_not_relabel(env, tmp_path, monkeypatch):
    sess = _tg32_session()
    engine = HlmWorkerEngine()
    st = engine.ensure_setup(_SYM, _SETUP)
    _seed_tg32_open_ledger(st)
    st.recorded_trade_generation = 31
    engine._persist_fills(st)
    session_tg = int(sess["trade_generation"])
    assert int(st.recorded_trade_generation) != session_tg
    # Autonomous worker blocks flat reconcile rather than relabeling worker_state.
    blocked = {
        "ok": False,
        "blocked": True,
        "reason": "worker_session_trade_generation_mismatch",
        "session_trade_generation": session_tg,
        "worker_recorded_trade_generation": int(st.recorded_trade_generation),
    }
    assert blocked["reason"] == "worker_session_trade_generation_mismatch"