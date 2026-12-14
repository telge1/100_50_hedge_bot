"""tg20-driven private WS ingestion wake and ingest-first reconcile."""

from __future__ import annotations

import json
import threading
import time
from decimal import Decimal
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from research_charts.hlm_autonomous_worker_v1 import (
    MESSAGE_QUEUE,
    _WAKE_QUEUE,
    drain_wake_queue_for_tests,
    reconcile_owned_session,
    simulate_private_ws_message_for_tests,
    stop_autonomous_worker,
)
from research_charts.hlm_autonomous_worker_config_v1 import autonomous_reconcile_interval_sec
from research_charts.hlm_live_real_store_v1 import save_real_session
from research_charts.hlm_live_ws_entry_fill_v1 import reset_entry_fill_accumulators
from research_charts.hlm_setup_actions_v1 import HEDGE_CLOSE_25, HEDGE_OPEN_50, MAIN_LONG_OPEN
from research_charts.hlm_live_real_worker_bridge_v1 import get_engine
from research_charts.hlm_setup_ledger_v1 import HlmSetupFill, apply_fill, replay_ledger
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from research_charts.hlm_ws_private_ingestion_wake_v1 import (
    INGESTION_WAKE_SOURCE,
    reset_ingestion_wake_state_for_tests,
)

_SYM = "DOGEUSDT"
_LIVE = "hlm-dogeusdt-baee881d-live"
_SETUP = "hlm-dogeusdt-baee881d"
_TP_OID = "8b935c01-7b0f-4b95-9262-50711a4c3cb4"
_EXEC_ID = "7da3d3dd-8f3f-5203-adce-57cba1050ebc"


@pytest.fixture
def env(tmp_path, monkeypatch):
    iso = apply_hlm_test_isolation(monkeypatch, tmp_path / "iso")
    worker_dir = iso["ud"] / "hlm_worker"
    worker_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr("research_charts.hlm_worker_status_v1.worker_data_dir", lambda: worker_dir)
    monkeypatch.setenv("HLM_LIVE_PREVIEW_ENABLED", "1")
    monkeypatch.setenv("HLM_AUTONOMOUS_WORKER_ENABLED", "1")
    monkeypatch.setenv("HLM_AUTONOMOUS_OBSERVE_ONLY", "1")
    monkeypatch.setenv("HLM_AUTONOMOUS_WS_ENABLED", "0")
    monkeypatch.setenv("HLM_ALLOW_STATE_WRITES", "1")
    monkeypatch.setenv("HLM_EXECUTION_TRACE_MODE", "FULL")
    monkeypatch.setenv("HLM_AUTONOMOUS_RECONCILE_INTERVAL_SEC", "3600")
    reset_entry_fill_accumulators()
    MESSAGE_QUEUE.clear()
    _WAKE_QUEUE.clear()
    reset_ingestion_wake_state_for_tests()
    monkeypatch.setattr(
        "hlm.reconciliation.post_fill_reconcile._sleep_retry_delay",
        lambda delay=1.0: None,
    )
    yield iso
    stop_autonomous_worker()


def _tg20_session() -> dict:
    prod = Path(
        "/home/telgenbuescher/projects/spread_recovery_hedge_short_dev/dashboard/research_charts/user_data"
        "/hlm_live_real_exec_v1/DOGEUSDT_hlm-dogeusdt-baee881d-live_real_exec.json"
    )
    if prod.is_file():
        s = json.loads(prod.read_text(encoding="utf-8"))
    else:
        s = {"symbol": _SYM, "live_setup_id": _LIVE, "trade_generation": 20, "real_session_active": True}
    s["trade_generation"] = 20
    s["real_session_active"] = True
    s.setdefault(
        "order_map",
        {
            "ll-22765e4135a5": {
                "order_id": _TP_OID,
                "hedge_action": "hedge_close_25",
                "partial_tp_qty": "125",
            }
        },
    )
    s.pop("hedge_close_25_fill_confirmed", None)
    return s


def _partial_tp_execution_msg() -> dict:
    return {
        "topic": "execution.linear",
        "data": [
            {
                "symbol": _SYM,
                "execId": _EXEC_ID,
                "orderId": _TP_OID,
                "orderLinkId": "",
                "side": "Buy",
                "execType": "Trade",
                "execQty": "125",
                "execPrice": "0.04767",
                "execTime": "1797069327112",
                "positionIdx": 2,
            }
        ],
    }


def _install_seeded_engine(monkeypatch) -> None:
    engine = get_engine(symbol=_SYM, setup_id=_LIVE)
    st = engine.ensure_setup(_SYM, _SETUP)
    state = replay_ledger([], hedge_setup_id=_SETUP, symbol=_SYM, data_source="WORKER")
    seen: set[str] = set()
    for row in (
        {
            "execution_id": "cbeb11af-8ae5-55b0-a275-71088ab81f93",
            "order_id": "cde9365b-0280-4e9f-ad66-1132dd5c6c58",
            "action": MAIN_LONG_OPEN,
            "side": "Buy",
            "position_idx": 1,
            "qty": Decimal("500"),
            "fill_price": Decimal("0.04768"),
        },
        {
            "execution_id": "5a4261c4-8f3f-5203-adce-57cba1050ebc",
            "order_id": "c2d068f5-8665-4c80-b0ff-882c93f088d0",
            "action": HEDGE_OPEN_50,
            "side": "Sell",
            "position_idx": 2,
            "qty": Decimal("250"),
            "fill_price": Decimal("0.04768"),
        },
    ):
        apply_fill(
            state,
            HlmSetupFill(
                hedge_setup_id=_SETUP,
                symbol=_SYM,
                execution_id=row["execution_id"],
                order_id=row["order_id"],
                order_link_id=None,
                timestamp="2026-12-12T09:29:40Z",
                side=row["side"],
                position_idx=row["position_idx"],
                action=row["action"],
                qty=row["qty"],
                fill_price=row["fill_price"],
                fee=Decimal("0"),
                fee_currency="USDT",
                data_source="WORKER",
            ),
            seen=seen,
        )
    st.accounting = state
    monkeypatch.setattr("research_charts.hlm_live_real_worker_bridge_v1.get_engine", lambda **kw: engine)


def _fake_executor():
    fake = MagicMock()
    fake.reconcile_positions.return_value = {"ok": True, "positions": {}}
    fake.fetch_open_orders.return_value = []
    return fake


def test_partial_tp_empty_link_schedules_ingestion_wake(env):
    save_real_session(_tg20_session())
    simulate_private_ws_message_for_tests(_partial_tp_execution_msg())
    assert len(MESSAGE_QUEUE) >= 1
    wakes = drain_wake_queue_for_tests()
    assert any(h.get("source") == INGESTION_WAKE_SOURCE for *_, h in wakes)


def test_position_and_order_topics_schedule_ingestion_without_entry_match(env):
    save_real_session(_tg20_session())
    simulate_private_ws_message_for_tests(
        {
            "topic": "position.linear",
            "data": [{"symbol": _SYM, "positionIdx": 1, "size": "500", "side": "Buy"}],
        }
    )
    simulate_private_ws_message_for_tests(
        {
            "topic": "order.linear",
            "data": [
                {
                    "symbol": _SYM,
                    "orderId": _TP_OID,
                    "orderLinkId": "",
                    "orderStatus": "Filled",
                    "cumExecQty": "125",
                    "positionIdx": 2,
                }
            ],
        }
    )
    assert len(MESSAGE_QUEUE) >= 2
    wakes = drain_wake_queue_for_tests()
    assert len(wakes) >= 1
    assert all(h.get("source") == INGESTION_WAKE_SOURCE for *_, h in wakes)


def test_ingest_processed_without_periodic_wait(env, monkeypatch):
    save_real_session(_tg20_session())
    fake_exec = _fake_executor()
    _install_seeded_engine(monkeypatch)
    monkeypatch.setattr(
        "research_charts.hlm_live_real_session_v1.HlmLiveRealSession.open",
        lambda *a, **k: MagicMock(executor=fake_exec, preview={}),
    )
    simulate_private_ws_message_for_tests(_partial_tp_execution_msg())
    wakes = drain_wake_queue_for_tests()
    ingest = next(h for *_, h in wakes if h.get("source") == INGESTION_WAKE_SOURCE)
    t0 = time.monotonic()
    out = reconcile_owned_session(_SYM, _LIVE, wake_hint=ingest)
    elapsed_ms = (time.monotonic() - t0) * 1000.0
    assert out.get("reconcile_deferred") != "setup_lock_busy"
    assert out["worker_tick"]["ws_ingest_only"] is True
    assert elapsed_ms < 2000.0
    assert autonomous_reconcile_interval_sec() >= 3600.0


def test_messages_during_drain_reschedule_ingestion(env, monkeypatch):
    save_real_session(_tg20_session())
    fake_exec = _fake_executor()
    _install_seeded_engine(monkeypatch)
    monkeypatch.setattr(
        "research_charts.hlm_live_real_session_v1.HlmLiveRealSession.open",
        lambda *a, **k: MagicMock(executor=fake_exec, preview={}),
    )
    simulate_private_ws_message_for_tests(_partial_tp_execution_msg())
    simulate_private_ws_message_for_tests(
        {
            "topic": "order.linear",
            "data": [{"symbol": _SYM, "orderId": _TP_OID, "orderStatus": "Filled", "cumExecQty": "125"}],
        }
    )
    assert len(MESSAGE_QUEUE) >= 2
    wakes = drain_wake_queue_for_tests()
    ingest = next(h for *_, h in wakes if h.get("source") == INGESTION_WAKE_SOURCE)
    out = reconcile_owned_session(_SYM, _LIVE, wake_hint=ingest)
    assert out["worker_tick"]["ws_ingest_only"] is True
    followup_wake = any(h.get("source") == INGESTION_WAKE_SOURCE for *_, h in list(_WAKE_QUEUE))
    assert followup_wake or len(MESSAGE_QUEUE) == 0


def test_lock_busy_ingestion_retried(env):
    save_real_session(_tg20_session())
    from research_charts.hlm_live_worker_queue_v1 import lock_for

    hold = threading.Event()
    released = threading.Event()

    def _holder():
        lock = lock_for(_SYM, _LIVE)
        lock.acquire()
        hold.set()
        released.wait(timeout=2.0)
        lock.release()

    simulate_private_ws_message_for_tests(_partial_tp_execution_msg())
    ingest = next(h for *_, h in drain_wake_queue_for_tests() if h["source"] == INGESTION_WAKE_SOURCE)
    t = threading.Thread(target=_holder, daemon=True)
    t.start()
    assert hold.wait(timeout=2.0)
    out_busy = reconcile_owned_session(_SYM, _LIVE, wake_hint=ingest)
    assert out_busy.get("reconcile_deferred") == "setup_lock_busy"
    released.set()
    t.join(timeout=3.0)
    assert any(h.get("source") == INGESTION_WAKE_SOURCE for *_, h in list(_WAKE_QUEUE))


def test_duplicate_execution_applied_once(env, monkeypatch):
    save_real_session(_tg20_session())
    fake_exec = _fake_executor()
    _install_seeded_engine(monkeypatch)
    monkeypatch.setattr(
        "research_charts.hlm_live_real_session_v1.HlmLiveRealSession.open",
        lambda *a, **k: MagicMock(executor=fake_exec, preview={}),
    )
    msg = _partial_tp_execution_msg()
    simulate_private_ws_message_for_tests(msg)
    simulate_private_ws_message_for_tests(msg)
    ingest = next(h for *_, h in drain_wake_queue_for_tests() if h["source"] == INGESTION_WAKE_SOURCE)
    out = reconcile_owned_session(_SYM, _LIVE, wake_hint=ingest)
    applied = [
        r
        for r in out["worker_tick"]["worker_results"]
        if r.get("topic") == "execution.linear" and r.get("status") == "applied"
    ]
    assert len(applied) <= 1


def test_periodic_background_reconcile_still_operational(env, monkeypatch):
    save_real_session(_tg20_session())
    fake_exec = _fake_executor()
    _install_seeded_engine(monkeypatch)
    monkeypatch.setattr(
        "research_charts.hlm_live_real_session_v1.HlmLiveRealSession.open",
        lambda *a, **k: MagicMock(executor=fake_exec, preview={}),
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_flat_position_reconcile_v1.needs_flat_position_lifecycle_reconcile",
        lambda _doc: False,
    )
    monkeypatch.setattr(
        "hlm.reconciliation.flat_position_lifecycle.needs_flat_position_lifecycle_reconcile",
        lambda _doc: False,
    )
    out = reconcile_owned_session(_SYM, _LIVE, wake_hint=None)
    assert out.get("reconcile_deferred") != "setup_lock_busy"
    assert "worker_tick" in out or out.get("ok") is True


def test_occupied_worker_blocks_ingest_until_release(env, monkeypatch):
    save_real_session(_tg20_session())
    fake_exec = _fake_executor()
    _install_seeded_engine(monkeypatch)
    monkeypatch.setattr(
        "research_charts.hlm_live_real_session_v1.HlmLiveRealSession.open",
        lambda *a, **k: MagicMock(executor=fake_exec, preview={}),
    )
    from research_charts.hlm_live_worker_queue_v1 import lock_for

    hold = threading.Event()
    released = threading.Event()

    def _holder():
        lock = lock_for(_SYM, _LIVE)
        lock.acquire()
        hold.set()
        released.wait(timeout=2.0)
        lock.release()

    simulate_private_ws_message_for_tests(_partial_tp_execution_msg())
    ingest = next(h for *_, h in drain_wake_queue_for_tests() if h["source"] == INGESTION_WAKE_SOURCE)
    t = threading.Thread(target=_holder, daemon=True)
    t.start()
    assert hold.wait(timeout=2.0)
    busy = reconcile_owned_session(_SYM, _LIVE, wake_hint=ingest)
    assert busy.get("reconcile_deferred") == "setup_lock_busy"
    released.set()
    t.join(timeout=3.0)
    follow = next(h for *_, h in drain_wake_queue_for_tests() if h["source"] == INGESTION_WAKE_SOURCE)
    t_free0 = time.monotonic()
    out = reconcile_owned_session(_SYM, _LIVE, wake_hint=follow)
    free_ms = (time.monotonic() - t_free0) * 1000.0
    assert out["worker_tick"]["ws_ingest_only"] is True
    assert free_ms < 2000.0


def test_idle_ingestion_queue_latency_budget(env, monkeypatch):
    save_real_session(_tg20_session())
    fake_exec = _fake_executor()
    _install_seeded_engine(monkeypatch)
    monkeypatch.setattr(
        "research_charts.hlm_live_real_session_v1.HlmLiveRealSession.open",
        lambda *a, **k: MagicMock(executor=fake_exec, preview={}),
    )
    samples: list[float] = []
    for _ in range(5):
        MESSAGE_QUEUE.clear()
        reset_ingestion_wake_state_for_tests()
        simulate_private_ws_message_for_tests(_partial_tp_execution_msg())
        msg = MESSAGE_QUEUE[-1]
        recv = (msg.get("_hlm_obs") or {}).get("received_mono")
        ingest = next(h for *_, h in drain_wake_queue_for_tests() if h["source"] == INGESTION_WAKE_SOURCE)
        reconcile_owned_session(_SYM, _LIVE, wake_hint=ingest)
        if isinstance(recv, (int, float)):
            samples.append((time.monotonic() - float(recv)) * 1000.0)
    assert samples
    assert max(samples) < 2000.0
    p95 = sorted(samples)[max(0, int(len(samples) * 0.95) - 1)]
    assert p95 < 500.0, f"idle ingest p95={p95}ms samples={samples}"