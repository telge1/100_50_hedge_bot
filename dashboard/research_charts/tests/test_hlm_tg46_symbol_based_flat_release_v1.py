"""TG46 — symbol-based flat release when exchange 0/0 but ledger retains historical residual.

Operator-approved behavior change (2026-12-22): physical lifecycle follows exchange
positions; ledger residual is archived, not a release veto, when recovery is exhausted.
"""

from __future__ import annotations

import sys
from decimal import Decimal
from pathlib import Path

import pytest

DASHBOARD_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(DASHBOARD_ROOT))

from research_charts.hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
from research_charts.hlm_live_flat_position_reconcile_v1 import (
    FLAT_RECONCILE_STATUS,
    reconcile_flat_position_lifecycle_session,
)
from research_charts.hlm_position_authority_v1 import clear_position_authority_store, ingest_rest_reconcile
from research_charts.hlm_setup_actions_v1 import HEDGE_OPEN_50, MAIN_LONG_OPEN
from research_charts.hlm_setup_ledger_v1 import HlmSetupFill, replay_ledger
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from research_charts.hlm_worker_engine_v1 import HlmWorkerEngine

_SYM = "DOGEUSDT"
_LIVE = "hlm-dogeusdt-tg46-live"
_SETUP = "hlm-dogeusdt-tg46"
_TG = 46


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
    yield iso


def _flat_snap():
    return {
        "ok": True,
        "long_qty": 0.0,
        "short_qty": 0.0,
        "open_orders_total": 0,
        "entry_open_matches": 0,
        "positions_ok": True,
        "open_orders_ok": True,
    }


def _session() -> dict:
    return {
        "symbol": _SYM,
        "live_setup_id": _LIVE,
        "trade_generation": _TG,
        "real_session_active": True,
        "entry_submit_status": "ORDER_CONFIRMED",
        "order_map": {
            LIVE_ENTRY_REF: {
                "order_id": "entry-tg46",
                "order_link_id": "h:tg46:entry:g46",
            }
        },
    }


def _seed_ledger_residual(st) -> None:
    st.recorded_trade_generation = _TG
    st.fills = [
        HlmSetupFill(
            hedge_setup_id=_SETUP,
            symbol=_SYM,
            execution_id="tg46-long-exec",
            order_id="entry-tg46",
            order_link_id="h:tg46:entry:g46",
            timestamp="1799000000000",
            side="Buy",
            position_idx=1,
            action=MAIN_LONG_OPEN,
            qty=Decimal("500"),
            fill_price=Decimal("0.05"),
            fee=Decimal("0"),
            fee_currency="USDT",
            data_source="WORKER",
        ),
        HlmSetupFill(
            hedge_setup_id=_SETUP,
            symbol=_SYM,
            execution_id="tg46-short-exec",
            order_id="hedge-tg46",
            order_link_id="h:tg46:hedge:g46",
            timestamp="1799000001000",
            side="Sell",
            position_idx=2,
            action=HEDGE_OPEN_50,
            qty=Decimal("250"),
            fill_price=Decimal("0.051"),
            fee=Decimal("0"),
            fee_currency="USDT",
            data_source="WORKER",
        ),
    ]
    st.accounting = replay_ledger(st.fills, hedge_setup_id=_SETUP, symbol=_SYM, data_source="WORKER")


def _seed_pa_flat(sess: dict) -> None:
    ingest_rest_reconcile(
        symbol=_SYM,
        live_setup_id=_LIVE,
        trade_generation=_TG,
        reconcile={
            "ok": True,
            "positions": {"ok": True, "long": [], "short": []},
            "positions_read": {"ok": True},
        },
    )


def test_tg46_exchange_flat_ledger_residual_physical_release(env, tmp_path):
    sess = _session()
    _seed_pa_flat(sess)
    engine = HlmWorkerEngine()
    st = engine.ensure_setup(_SYM, _SETUP)
    _seed_ledger_residual(st)
    engine._persist_fills(st)
    exec_root = tmp_path / "exec"
    exec_root.mkdir(parents=True, exist_ok=True)
    tg_before = int(sess["trade_generation"])
    fill_count_before = len(st.fills)
    out = reconcile_flat_position_lifecycle_session(
        symbol=_SYM,
        live_setup_id=_LIVE,
        session=sess,
        exchange_snapshot=_flat_snap(),
        worker_state=st,
        exec_root=exec_root,
        persist_preview=False,
    )
    assert out.get("released") is True
    assert out.get("mode") == "symbol_based_flat_release_with_ledger_residual_archived"
    assert not out.get("accounting_recovery_pending")
    assert sess["entry_submit_status"] == FLAT_RECONCILE_STATUS
    assert sess["trade_generation"] == tg_before + 1
    assert sess.get("historical_accounting_incomplete") is True
    assert sess.get("terminal_ledger_residual_records")
    archives = sess["terminal_ledger_residual_records"]
    last = archives[-1]["ledger_residual_qtys"]
    assert Decimal(str(last.get("long_qty") or "0")) > 0
    assert archives[-1]["remaining_deficits"][0]["reason"] == "ledger_residual_qty"


def test_tg46_idempotent_second_flat_pass(env, tmp_path):
    sess = _session()
    _seed_pa_flat(sess)
    st = HlmWorkerEngine().ensure_setup(_SYM, _SETUP)
    _seed_ledger_residual(st)
    exec_root = tmp_path / "exec"
    exec_root.mkdir(parents=True, exist_ok=True)
    first = reconcile_flat_position_lifecycle_session(
        symbol=_SYM,
        live_setup_id=_LIVE,
        session=sess,
        exchange_snapshot=_flat_snap(),
        worker_state=st,
        exec_root=exec_root,
        persist_preview=False,
    )
    assert first.get("released")
    second = reconcile_flat_position_lifecycle_session(
        symbol=_SYM,
        live_setup_id=_LIVE,
        session=sess,
        exchange_snapshot=_flat_snap(),
        worker_state=st,
        exec_root=exec_root,
        persist_preview=False,
    )
    assert second.get("skipped") == "no_flat_reconcile_needed" or second.get("released") is not True


def test_open_position_blocks_release(env, tmp_path):
    sess = _session()
    snap = {**_flat_snap(), "long_qty": 100.0}
    out = reconcile_flat_position_lifecycle_session(
        symbol=_SYM,
        live_setup_id=_LIVE,
        session=sess,
        exchange_snapshot=snap,
        exec_root=tmp_path / "exec",
        persist_preview=False,
    )
    assert not out.get("released")
    assert sess["real_session_active"] is True


def test_incomplete_snapshot_blocks_release(env, tmp_path):
    sess = _session()
    snap = {**_flat_snap(), "positions_ok": False, "long_qty": None}
    out = reconcile_flat_position_lifecycle_session(
        symbol=_SYM,
        live_setup_id=_LIVE,
        session=sess,
        exchange_snapshot=snap,
        exec_root=tmp_path / "exec",
        persist_preview=False,
    )
    assert not out.get("released")


def test_entry_inflight_blocks_release(env, tmp_path):
    sess = _session()
    sess["entry_submit_inflight"] = True
    out = reconcile_flat_position_lifecycle_session(
        symbol=_SYM,
        live_setup_id=_LIVE,
        session=sess,
        exchange_snapshot=_flat_snap(),
        exec_root=tmp_path / "exec",
        persist_preview=False,
    )
    assert not out.get("released")