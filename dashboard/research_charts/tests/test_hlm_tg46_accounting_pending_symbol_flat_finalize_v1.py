"""TG46 production accounting-pending snapshot — symbol-flat finalize via worker tick (isolated)."""

from __future__ import annotations

import json
import queue
import shutil
import sys
from collections import deque
from decimal import Decimal
from pathlib import Path

import pytest

DASHBOARD_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(DASHBOARD_ROOT))

from research_charts.hlm_dashboard_state_events_v1 import (
    SCHEMA_HLM_DASHBOARD_STATE_EVENT_V1,
    publish_confirmed_hlm_dashboard_state_after_persist,
    register_dashboard_state_events_client,
    unregister_dashboard_state_events_client,
)
from research_charts.hlm_flat_accounting_recovery_v1 import (
    FLAT_ACCOUNTING_RECOVERY_PENDING_STATUS,
    maybe_finalize_flat_accounting_recovery_at_worker_tick,
    session_accounting_recovery_pending,
)
from research_charts.hlm_live_flat_position_reconcile_v1 import FLAT_RECONCILE_STATUS
from research_charts.hlm_live_real_store_v1 import load_real_session, save_real_session
from research_charts.hlm_live_real_worker_bridge_v1 import get_engine, process_real_worker_tick
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from research_charts.hlm_worker_engine_v1 import HlmWorkerEngine

_FIX = Path(__file__).resolve().parent / "fixtures" / "tg46_production_accounting_pending_20261222"
_SYM = "DOGEUSDT"
_LIVE = "hlm-dogeusdt-baee881d-live"
_SETUP = "hlm-dogeusdt-baee881d"
_TG = 46


def _flat_exchange_mocks(monkeypatch):
    monkeypatch.setattr(
        "research_charts.hlm_bybit_readonly_v1.fetch_positions",
        lambda _sym: {
            "ok": True,
            "long": [{"size": "0", "symbol": _SYM, "positionIdx": 1}],
            "short": [{"size": "0", "symbol": _SYM, "positionIdx": 2}],
        },
    )
    monkeypatch.setattr(
        "research_charts.hlm_bybit_readonly_v1.fetch_open_orders",
        lambda _sym: {"ok": True, "orders": []},
    )


@pytest.fixture
def tg46_env(tmp_path, monkeypatch):
    iso = apply_hlm_test_isolation(monkeypatch, tmp_path / "iso")
    worker_dir = iso["ud"] / "hlm_worker"
    worker_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr("research_charts.hlm_worker_status_v1.worker_data_dir", lambda: worker_dir)
    monkeypatch.setenv("HLM_ALLOW_STATE_WRITES", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "0")
    from research_charts import hlm_setup_registry_v1 as reg_mod

    reg_mod._save({_SYM: _SETUP})
    _flat_exchange_mocks(monkeypatch)

    session = json.loads((_FIX / "session.json").read_text(encoding="utf-8"))
    save_real_session(session, root=iso["real_exec"])
    shutil.copy2(_FIX / "ledger.json", worker_dir / "ledger_hlm-dogeusdt-baee881d.json")
    return iso


def test_tg46_production_snapshot_symbol_flat_finalize(tg46_env, monkeypatch):
    import research_charts.hlm_flat_accounting_recovery_v1 as facc

    calls: list[str] = []
    original = facc.try_recover_session_accounting_deficits

    def _spy_recover(*args, **kwargs):
        calls.append("try_recover_session_accounting_deficits")
        return original(*args, **kwargs)

    monkeypatch.setattr(facc, "try_recover_session_accounting_deficits", _spy_recover)
    archive_calls: list[int] = []

    from hlm.reconciliation import flat_position_lifecycle as fpl

    original_archive = fpl._archive_historical_ledger_residual_before_release

    def _spy_archive(*args, **kwargs):
        archive_calls.append(1)
        return original_archive(*args, **kwargs)

    monkeypatch.setattr(fpl, "_archive_historical_ledger_residual_before_release", _spy_archive)

    out = maybe_finalize_flat_accounting_recovery_at_worker_tick(
        symbol=_SYM,
        live_setup_id=_LIVE,
        executor=object(),
    )
    assert calls and calls[0] == "try_recover_session_accounting_deficits"
    assert archive_calls == [1]
    assert out.get("finalized") is True
    assert out.get("mode") == "accounting_pending_symbol_flat_release_with_ledger_residual_archived"

    doc = load_real_session(_SYM, _LIVE, root=tg46_env["real_exec"])
    assert int(doc["trade_generation"]) == _TG + 1
    assert doc["entry_submit_status"] == FLAT_RECONCILE_STATUS
    assert not session_accounting_recovery_pending(doc)
    assert doc.get("accounting_recovery_pending") in (None, {})
    assert doc.get("historical_accounting_incomplete") is True
    assert doc.get("terminal_ledger_residual_records")
    archives = doc["terminal_ledger_residual_records"]
    assert archives[-1]["remaining_deficits"][0]["reason"] == "ledger_residual_qty"
    assert Decimal(str(archives[-1]["ledger_residual_qtys"].get("long_qty") or "0")) == Decimal("500")
    assert doc.get("exit_legs") in (None, {})
    assert doc.get("order_map") == {}

    eng = HlmWorkerEngine()
    eng._require_full = True
    st = eng.ensure_setup(_SYM, _SETUP)
    eng._load_fills(st)
    assert st.accounting is not None
    assert st.accounting.long_qty == 0 and st.accounting.short_qty == 0
    assert int(st.recorded_trade_generation or 0) == _TG + 1

    second = maybe_finalize_flat_accounting_recovery_at_worker_tick(
        symbol=_SYM,
        live_setup_id=_LIVE,
        executor=object(),
    )
    assert second is None


def test_worker_finalize_publishes_single_terminal_sse(tg46_env, monkeypatch):
    publish_calls: list[dict] = []

    def _capture(sym, sid, **kwargs):
        publish_calls.append({"symbol": sym, "live_setup_id": sid, **kwargs})
        return {"schema": SCHEMA_HLM_DASHBOARD_STATE_EVENT_V1, "reason": kwargs.get("reason")}

    monkeypatch.setattr(
        "research_charts.hlm_dashboard_state_events_v1.publish_confirmed_hlm_dashboard_state_after_persist",
        _capture,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_real_worker_bridge_v1._message_queue",
        lambda: deque(),
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_real_worker_bridge_v1._start_ws_listener_if_needed",
        lambda: None,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_real_clean_start_v1.worker_sync_marker_blocks_dependent",
        lambda *a, **k: False,
    )

    tick = process_real_worker_tick(
        symbol=_SYM,
        live_setup_id=_LIVE,
        setup_id=_LIVE,
        executor=object(),
        observe_only=True,
    )
    assert (tick.get("flat_accounting_recovery") or {}).get("finalized") is True
    assert len(publish_calls) == 1
    assert publish_calls[0]["reason"] == "worker_flat_accounting_recovery_finalized"
    assert int(publish_calls[0]["session_doc"]["trade_generation"]) == _TG + 1

    tick2 = process_real_worker_tick(
        symbol=_SYM,
        live_setup_id=_LIVE,
        setup_id=_LIVE,
        executor=object(),
        observe_only=True,
    )
    assert tick2.get("flat_accounting_recovery") is None
    assert len(publish_calls) == 1


def test_sse_dedup_on_duplicate_finalize_publish(tg46_env, monkeypatch):
    fin = maybe_finalize_flat_accounting_recovery_at_worker_tick(
        symbol=_SYM,
        live_setup_id=_LIVE,
        executor=object(),
    )
    assert fin and fin.get("finalized")
    terminal = load_real_session(_SYM, _LIVE, root=tg46_env["real_exec"])
    monkeypatch.setattr(
        "research_charts.hlm_dashboard_state_events_v1.build_confirmed_dashboard_state_payload",
        lambda _sym, _sid: {
            "ok": True,
            "real_session_active": False,
            "session": terminal,
        },
    )
    q: queue.Queue[str] = register_dashboard_state_events_client()
    try:
        first = publish_confirmed_hlm_dashboard_state_after_persist(
            _SYM,
            _LIVE,
            reason="worker_flat_accounting_recovery_finalized",
            session_doc=terminal,
        )
        dup = publish_confirmed_hlm_dashboard_state_after_persist(
            _SYM,
            _LIVE,
            reason="worker_flat_accounting_recovery_finalized",
            session_doc=terminal,
        )
        assert first is not None
        assert dup is None
        assert q.qsize() == 1
    finally:
        unregister_dashboard_state_events_client(q)


def test_open_orders_block_finalize(tg46_env, monkeypatch):
    monkeypatch.setattr(
        "research_charts.hlm_bybit_readonly_v1.fetch_open_orders",
        lambda _sym: {
            "ok": True,
            "orders": [{"orderId": "ord-1", "symbol": _SYM, "qty": "100"}],
        },
    )
    out = maybe_finalize_flat_accounting_recovery_at_worker_tick(
        symbol=_SYM,
        live_setup_id=_LIVE,
        executor=object(),
    )
    assert out.get("accounting_recovery_pending") is True
    assert not out.get("finalized")
    assert out.get("flat_release_eligibility", {}).get("reason") in (
        "open_orders_remain",
        "owned_non_terminal_orders",
        "incomplete_exchange_bundle",
    )


def test_entry_submit_inflight_blocks_finalize(tg46_env, monkeypatch):
    doc = json.loads((_FIX / "session.json").read_text(encoding="utf-8"))
    doc["entry_submit_inflight"] = True
    save_real_session(doc, root=tg46_env["real_exec"])
    out = maybe_finalize_flat_accounting_recovery_at_worker_tick(
        symbol=_SYM,
        live_setup_id=_LIVE,
        executor=object(),
    )
    assert out.get("accounting_recovery_pending") is True
    assert not out.get("finalized")
    assert (out.get("flat_release_eligibility") or {}).get("reason") == "entry_submit_inflight"


def test_owned_order_deficit_blocks_symbol_residual_release(tg46_env, monkeypatch):
    """Non-residual accounting deficits must not use ledger-residual archive path."""
    import research_charts.hlm_flat_accounting_recovery_v1 as facc

    doc = json.loads((_FIX / "session.json").read_text(encoding="utf-8"))
    doc.setdefault("order_map", {}).setdefault("live-entry", {})["order_id"] = "orphan-owned-order"
    save_real_session(doc, root=tg46_env["real_exec"])

    def _fake_deficits(*_a, **_k):
        return [{"reason": "owned_order_execution_gap", "order_id": "orphan-owned-order"}]

    monkeypatch.setattr(facc, "accounting_deficits_for_session", _fake_deficits)
    out = maybe_finalize_flat_accounting_recovery_at_worker_tick(
        symbol=_SYM,
        live_setup_id=_LIVE,
        executor=object(),
    )
    assert not out.get("finalized")
    assert out.get("accounting_recovery_pending") is True
    assert out.get("reason") in ("worker_ledger_not_flat_after_recovery", None)
    assert out.get("mode") != "accounting_pending_symbol_flat_release_with_ledger_residual_archived"
    assert int(load_real_session(_SYM, _LIVE, root=tg46_env["real_exec"])["trade_generation"]) == _TG


def test_open_position_blocks_accounting_pending_symbol_release(tg46_env, monkeypatch):
    monkeypatch.setattr(
        "research_charts.hlm_bybit_readonly_v1.fetch_positions",
        lambda _sym: {
            "ok": True,
            "long": [{"size": "100", "symbol": _SYM, "positionIdx": 1}],
            "short": [{"size": "0", "symbol": _SYM, "positionIdx": 2}],
        },
    )
    out = maybe_finalize_flat_accounting_recovery_at_worker_tick(
        symbol=_SYM,
        live_setup_id=_LIVE,
        executor=object(),
    )
    assert out.get("accounting_recovery_pending") is True
    assert not out.get("finalized")
    doc = load_real_session(_SYM, _LIVE, root=tg46_env["real_exec"])
    assert int(doc["trade_generation"]) == _TG
    assert doc.get("entry_submit_status") == FLAT_ACCOUNTING_RECOVERY_PENDING_STATUS