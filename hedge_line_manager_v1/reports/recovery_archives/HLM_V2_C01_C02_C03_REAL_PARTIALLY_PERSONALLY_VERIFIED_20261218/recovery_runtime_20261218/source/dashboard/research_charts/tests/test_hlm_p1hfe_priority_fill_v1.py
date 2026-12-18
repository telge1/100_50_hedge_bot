"""P1HF-E — priority WS fill processing (isolated fake exchange)."""

from __future__ import annotations

import threading
import time
from decimal import Decimal
from unittest.mock import MagicMock

import pytest

from research_charts.hlm_autonomous_worker_v1 import (
    _WAKE_QUEUE,
    _schedule_wake,
    _wake_pending_for,
    reconcile_owned_session,
)
from research_charts.hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
from research_charts.hlm_live_pending_entry_v1 import reconcile_pending_entry_session
from research_charts.hlm_live_real_store_v1 import save_real_session
from research_charts.hlm_live_store_v1 import save_preview
from research_charts.hlm_live_worker_queue_v1 import serialized_setup
from research_charts.hlm_order_ownership_v1 import setup_order_link_id
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation


@pytest.fixture
def p1hfe_env(tmp_path, monkeypatch):
    paths = apply_hlm_test_isolation(monkeypatch, tmp_path / "iso")
    monkeypatch.setenv("HLM_LIVE_PREVIEW_ENABLED", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setenv("HLM_ALLOW_STATE_WRITES", "1")
    monkeypatch.setenv("HLM_AUTONOMOUS_OBSERVE_ONLY", "1")
    _WAKE_QUEUE.clear()
    yield paths
    _WAKE_QUEUE.clear()


def _pending_doc(sym: str, sid: str, *, gen: int) -> dict:
    setup = sid.replace("-live", "")
    link = setup_order_link_id(setup, "live-entry", generation=gen)
    return {
        "symbol": sym,
        "live_setup_id": sid,
        "entry_submit_status": "EXCHANGE_ACCEPTED",
        "entry_order_link_generation": gen,
        "pending_entry_session_active": True,
        "real_session_active": False,
        "order_map": {LIVE_ENTRY_REF: {"order_id": f"oid-g{gen}", "order_link_id": link}},
    }


def test_exec_id_wake_prepended_to_queue():
    _WAKE_QUEUE.clear()
    _schedule_wake("DOGEUSDT", "sid-a", {"reason": "periodic"})
    _schedule_wake("DOGEUSDT", "sid-b", {"exec_id": "fast-1", "symbol": "DOGEUSDT"})
    assert _WAKE_QUEUE[0][1] == "sid-b"
    assert _WAKE_QUEUE[0][2].get("queue_enqueued_mono")


def test_wake_pending_for_session_detected():
    _WAKE_QUEUE.clear()
    assert _wake_pending_for("DOGEUSDT", "sid-x") is False
    _schedule_wake("DOGEUSDT", "sid-x", {"exec_id": "e1"})
    assert _wake_pending_for("DOGEUSDT", "sid-x") is True


def test_priority_pending_skips_slow_terminal_when_position_positive(p1hfe_env, monkeypatch):
    sym, sid = "DOGEUSDT", "hlm-dogeusdt-p1hfe-live"
    save_real_session(_pending_doc(sym, sid, gen=7), root=p1hfe_env["real_exec"])
    save_preview(
        {"symbol": sym, "live_setup_id": sid, "revision": 1, "strategy": {"planned_long_qty": "150"}},
        root=p1hfe_env["preview"],
    )

    fake_exec = MagicMock()
    fake_exec.reconcile_positions.return_value = {
        "positions": {"ok": True, "long": [{"size": "150", "positionIdx": 1}]}
    }
    fake_exec._om_or_load.return_value = fake_exec

    terminal_called = {"n": 0}

    import research_charts.hlm_live_order_terminal_v1 as term

    def _boom(*a, **kw):
        terminal_called["n"] += 1
        return {"terminal_confirmed": False}

    monkeypatch.setattr(term, "resolve_order_terminal", _boom)
    monkeypatch.setattr(
        "research_charts.hlm_exit_state_v1.init_real_exit_state_from_preview",
        lambda *a, **k: None,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_real_store_v1.save_real_session",
        lambda *a, **k: None,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_store_v1.save_preview",
        lambda *a, **k: None,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_real_worker_bridge_v1.get_engine",
        lambda **kw: None,
    )

    out = reconcile_pending_entry_session(
        symbol=sym,
        live_setup_id=sid,
        doc=_pending_doc(sym, sid, gen=7),
        executor=fake_exec,
        priority_ws_fill=True,
    )
    assert terminal_called["n"] == 0
    assert out["terminal_probe"]["via"] == "ws_priority_position_probe"


def test_priority_wake_reuses_position_probe_in_worker(p1hfe_env, monkeypatch):
    sym, sid = "DOGEUSDT", "hlm-dogeusdt-probe-live"
    exec_root = p1hfe_env["real_exec"]
    save_real_session(_pending_doc(sym, sid, gen=9), root=exec_root)

    pos_calls = {"n": 0}
    fake_exec = MagicMock()

    def _positions(**kw):
        pos_calls["n"] += 1
        return {"positions": {"ok": True, "long": [{"size": "150", "positionIdx": 1}]}}

    fake_exec.reconcile_positions.side_effect = _positions
    fake_exec._om_or_load.return_value = fake_exec

    import research_charts.hlm_live_pending_entry_v1 as pend

    def _pending(**kw):
        return {
            "ok": True,
            "promoted_to_real_session": True,
            "actual_exchange_writes": 0,
            "long_qty_probe": "150",
        }

    monkeypatch.setattr(pend, "reconcile_pending_entry_session", _pending)
    monkeypatch.setattr(
        "research_charts.hlm_live_flat_position_reconcile_v1.needs_flat_position_lifecycle_reconcile",
        lambda _d: False,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_real_session_v1.HlmLiveRealSession.open",
        lambda *a, **k: MagicMock(
            executor=fake_exec,
            preview={"strategy": {"planned_long_qty": "150", "preparation_mode": "entry_only"}},
        ),
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_store_v1.load_preview",
        lambda *a, **k: {"strategy": {"planned_long_qty": "150", "preparation_mode": "entry_only"}},
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_real_session_v1.real_session_active",
        lambda *a, **k: True,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_real_worker_bridge_v1.process_real_worker_tick",
        lambda **kw: {"ok": True, "actual_exchange_writes": 0},
    )

    captured: list[dict] = []

    import research_charts.hlm_autonomous_worker_v1 as aw

    monkeypatch.setattr(
        aw,
        "append_audit_event",
        lambda **kw: captured.append(kw.get("payload") or {}),
    )

    hint = {
        "exec_id": "exec-priority-1",
        "exec_time": "1700000005000",
        "symbol": sym,
        "live_setup_id": sid,
        "correlation_id": "hlm-ws-fill:DOGEUSDT:exec-priority-1",
        "queue_enqueued_mono": time.monotonic() - 0.05,
    }
    out = reconcile_owned_session(sym, sid, wake_hint=hint, exec_root=exec_root)
    assert out["actual_exchange_writes"] == 0
    assert pos_calls["n"] == 0
    assert captured[-1]["meta"].get("position_probe_reused") is True
    assert captured[-1]["meta"].get("priority_ws_fill") is True
    assert captured[-1].get("audit_ts_marks_end_of_reconcile") is True
    assert "wall_utc" in captured[-1]


def test_background_periodic_defers_when_personal_holds_lock(p1hfe_env):
    sym, sid = "DOGEUSDT", "hlm-dogeusdt-defer-live"
    save_real_session(_pending_doc(sym, sid, gen=4), root=p1hfe_env["real_exec"])
    personal_holds = threading.Event()

    def _personal():
        with serialized_setup(sym, sid, blocking=True):
            personal_holds.set()
            time.sleep(0.25)

    threading.Thread(target=_personal, daemon=True).start()
    assert personal_holds.wait(timeout=2)
    out = reconcile_owned_session(sym, sid, exec_root=p1hfe_env["real_exec"])
    assert out.get("reconcile_deferred") == "setup_lock_busy"


def test_priority_ws_uses_blocking_lock_not_deferred(p1hfe_env, monkeypatch):
    sym, sid = "DOGEUSDT", "hlm-dogeusdt-block-live"
    save_real_session(_pending_doc(sym, sid, gen=6), root=p1hfe_env["real_exec"])
    personal_holds = threading.Event()

    def _personal():
        with serialized_setup(sym, sid, blocking=True):
            personal_holds.set()
            time.sleep(0.35)

    threading.Thread(target=_personal, daemon=True).start()
    assert personal_holds.wait(timeout=2)

    import research_charts.hlm_live_pending_entry_v1 as pend

    monkeypatch.setattr(
        pend,
        "reconcile_pending_entry_session",
        lambda **kw: {"ok": True, "actual_exchange_writes": 0, "long_qty_probe": "0"},
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_flat_position_reconcile_v1.needs_flat_position_lifecycle_reconcile",
        lambda _d: False,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_real_session_v1.HlmLiveRealSession.open",
        lambda *a, **k: MagicMock(executor=MagicMock(reconcile_positions=lambda **k: {"positions": {"ok": True, "long": []}})),
    )
    monkeypatch.setattr("research_charts.hlm_live_store_v1.load_preview", lambda *a, **k: {})

    wait_t0 = time.monotonic()
    out = reconcile_owned_session(
        sym,
        sid,
        wake_hint={"exec_id": "e-block", "symbol": sym, "live_setup_id": sid},
        exec_root=p1hfe_env["real_exec"],
    )
    wait_ms = (time.monotonic() - wait_t0) * 1000.0
    assert out.get("reconcile_deferred") != "setup_lock_busy"
    assert wait_ms >= 120.0


def test_fake_timing_priority_faster_than_slow_terminal_poll(p1hfe_env, monkeypatch):
    sym, sid = "DOGEUSDT", "hlm-dogeusdt-timing-live"
    doc_fill = _pending_doc(sym, sid, gen=11)
    doc_bg = _pending_doc(sym, sid.replace("timing", "timing-bg"), gen=12)
    fake_fill = MagicMock()
    fake_fill.reconcile_positions.return_value = {
        "positions": {"ok": True, "long": [{"size": "150", "positionIdx": 1}]}
    }
    fake_fill._om_or_load.return_value = fake_fill
    fake_fill.fetch_open_orders.return_value = []

    fake_bg = MagicMock()
    fake_bg.reconcile_positions.return_value = {"positions": {"ok": True, "long": []}}
    fake_bg._om_or_load.return_value = fake_bg
    fake_bg.fetch_open_orders.return_value = []

    import research_charts.hlm_live_order_terminal_v1 as term

    def _slow(*a, **kw):
        time.sleep(0.2)
        return {"terminal_confirmed": True, "status": "New", "via": "order_history", "ok": True}

    monkeypatch.setattr(term, "resolve_order_terminal", _slow)
    monkeypatch.setattr(
        "research_charts.hlm_exit_state_v1.init_real_exit_state_from_preview",
        lambda *a, **k: None,
    )
    monkeypatch.setattr("research_charts.hlm_live_real_store_v1.save_real_session", lambda *a, **k: None)
    monkeypatch.setattr("research_charts.hlm_live_store_v1.save_preview", lambda *a, **k: None)
    monkeypatch.setattr("research_charts.hlm_live_real_worker_bridge_v1.get_engine", lambda **kw: None)

    t0 = time.monotonic()
    reconcile_pending_entry_session(
        symbol=sym,
        live_setup_id=sid,
        doc=doc_fill,
        executor=fake_fill,
        priority_ws_fill=True,
    )
    priority_ms = (time.monotonic() - t0) * 1000.0

    t1 = time.monotonic()
    reconcile_pending_entry_session(
        symbol=sym,
        live_setup_id=doc_bg["live_setup_id"],
        doc=doc_bg,
        executor=fake_bg,
        background_periodic=True,
    )
    background_ms = (time.monotonic() - t1) * 1000.0

    assert priority_ms < 80.0
    assert background_ms >= 150.0


def test_market_confirmed_long_wake_skips_pending_and_position_probe(p1hfe_env, monkeypatch):
    sym, sid = "DOGEUSDT", "hlm-dogeusdt-market-live"
    exec_root = p1hfe_env["real_exec"]
    save_real_session(
        {
            "symbol": sym,
            "live_setup_id": sid,
            "real_session_active": True,
            "pending_entry_session_active": False,
            "entry_submit_status": "ORDER_CONFIRMED",
            "order_map": {LIVE_ENTRY_REF: {"order_id": "mkt-oid-1"}},
        },
        root=exec_root,
    )
    pos_calls = {"n": 0}
    fake_exec = MagicMock()

    def _positions(**kw):
        pos_calls["n"] += 1
        return {"positions": {"ok": True, "long": [{"size": "999", "positionIdx": 1}]}}

    fake_exec.reconcile_positions.side_effect = _positions
    fake_exec._om_or_load.return_value = fake_exec
    monkeypatch.setattr(
        "research_charts.hlm_live_flat_position_reconcile_v1.needs_flat_position_lifecycle_reconcile",
        lambda _d: False,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_real_session_v1.HlmLiveRealSession.open",
        lambda *a, **k: MagicMock(
            executor=fake_exec,
            preview={"strategy": {"planned_long_qty": "200", "preparation_mode": "full_hedge"}},
        ),
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_store_v1.load_preview",
        lambda *a, **k: {
            "strategy": {"planned_long_qty": "200", "preparation_mode": "full_hedge"},
            "action_lines": [{"hedge_action": "hedge_open_50", "live_line_ref": "ll-1"}],
        },
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_real_session_v1.real_session_active",
        lambda *a, **k: True,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_real_worker_bridge_v1.process_real_worker_tick",
        lambda **kw: {"ok": True, "actual_exchange_writes": 0},
    )
    captured: list[dict] = []
    import research_charts.hlm_autonomous_worker_v1 as aw

    monkeypatch.setattr(aw, "append_audit_event", lambda **kw: captured.append(kw.get("payload") or {}))
    monkeypatch.setattr(
        "research_charts.hlm_autonomous_worker_config_v1.autonomous_observe_only",
        lambda: False,
    )
    monkeypatch.setattr(
        "research_charts.hlm_hedge_execution_gate_v1.hedge_execution_writes_allowed",
        lambda: True,
    )
    monkeypatch.setattr(
        "research_charts.hlm_hedge_execution_scope_v1.hedge_scope_is_initial_p1hfg_only",
        lambda: True,
    )
    hint = {
        "exec_id": "market-entry_order_confirmed:mkt-oid-1",
        "symbol": sym,
        "live_setup_id": sid,
        "confirmed_long_qty": "200",
    }
    reconcile_owned_session(sym, sid, wake_hint=hint, exec_root=exec_root)
    assert pos_calls["n"] == 0
    assert captured[-1]["meta"].get("position_probe_reused") is True
    assert captured[-1]["meta"].get("priority_ws_fill") is True