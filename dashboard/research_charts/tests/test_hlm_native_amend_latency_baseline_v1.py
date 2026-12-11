"""Deterministic setup-lock baselines for native amend latency. Mock transports only.

Ordering uses events. Hold durations of 4 s and 11 s are real monotonic sleeps
started only after the amend thread is blocked on the setup lock. Exchange
transport is a local 40 ms sleep, not a Bybit call, and is not the production
free-lock HTTP wall of 1334–1347 ms.
"""

from __future__ import annotations

import json
import threading
import time
from typing import Any

import pytest

from research_charts.hlm_entry_amend_timing_v1 import entry_amend_timing_scope
from research_charts.hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
from research_charts.hlm_live_real_store_v1 import save_real_session
from research_charts.hlm_live_store_v1 import save_preview
from research_charts.hlm_live_worker_queue_v1 import serialized_setup
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation

MOCK_TRANSPORT_S = 0.04
_RESULTS: list[dict[str, Any]] = []


class _ProbeLock:
    """Test lock that signals when a blocking acquire must wait."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self.blocked = threading.Event()

    def acquire(self, blocking: bool = True, timeout: float = -1) -> bool:
        if not blocking:
            if timeout is None or timeout < 0:
                return self._lock.acquire(blocking=False)
            return bool(self._lock.acquire(blocking=False, timeout=timeout))
        if self._lock.acquire(blocking=False):
            return True
        self.blocked.set()
        if timeout is None or timeout < 0:
            return bool(self._lock.acquire(blocking=True))
        return bool(self._lock.acquire(blocking=True, timeout=timeout))

    def release(self) -> None:
        self._lock.release()


@pytest.fixture
def lock_env(tmp_path, monkeypatch):
    paths = apply_hlm_test_isolation(monkeypatch, tmp_path / "iso")
    monkeypatch.setenv("HLM_LIVE_PREVIEW_ENABLED", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setenv("HLM_ALLOW_STATE_WRITES", "1")
    monkeypatch.setenv("HLM_AUTONOMOUS_OBSERVE_ONLY", "1")
    probe = _ProbeLock()
    import research_charts.hlm_live_worker_queue_v1 as queue

    monkeypatch.setattr(queue, "lock_for", lambda symbol, live_setup_id: probe)
    import research_charts.hlm_live_real_execution_v1 as execution

    def _positions(self, *, symbol: str) -> dict[str, Any]:
        return {"ok": True, "symbol": symbol, "actual_exchange_writes": 0, "mocked": True}

    monkeypatch.setattr(execution.HlmLiveRealExecutor, "reconcile_positions", _positions)
    return {"paths": paths, "probe": probe}


def _save_pending(sym: str, sid: str, paths: dict) -> None:
    save_preview(
        {
            "symbol": sym,
            "live_setup_id": sid,
            "revision": 1,
            "strategy": {"planned_long_qty": "200", "entry_type": "Limit"},
            "action_lines": [],
            "readiness": {"variant": "A"},
        },
        root=paths["preview"],
    )
    save_real_session(
        {
            "symbol": sym,
            "live_setup_id": sid,
            "entry_submit_status": "EXCHANGE_ACCEPTED",
            "entry_order_link_generation": 15,
            "pending_entry_session_active": True,
            "real_session_active": False,
            "order_map": {LIVE_ENTRY_REF: {"order_id": "oid-baseline", "order_link_id": "h:test:g15"}},
        },
        root=paths["real_exec"],
    )


def _record(row: dict[str, Any]) -> None:
    _RESULTS.append(row)
    print("P1_BASELINE " + json.dumps(row, sort_keys=True))


def test_scenario_a_personal_amend_holds_lock_periodic_defers(lock_env):
    from research_charts.hlm_autonomous_worker_v1 import reconcile_owned_session

    sym, sid = "DOGEUSDT", "hlm-baseline-scenario-a"
    _save_pending(sym, sid, lock_env["paths"])
    release = threading.Event()
    holding = threading.Event()
    writes = {"n": 0}

    def _personal() -> None:
        with entry_amend_timing_scope(drag_id="scenario-a") as timing:
            with serialized_setup(sym, sid, blocking=True):
                holding.set()
                writes["n"] += 1
                assert release.wait(timeout=5)
            _record(
                {
                    "scenario": "A",
                    "setup_lock_wait_ms": timing.to_dict()["setup_lock_wait_ms"],
                    "amend_exchange_writes": writes["n"],
                }
            )

    personal = threading.Thread(target=_personal, daemon=True)
    personal.start()
    assert holding.wait(timeout=2)
    out = reconcile_owned_session(sym, sid, exec_root=lock_env["paths"]["real_exec"])
    assert out.get("reconcile_deferred") == "setup_lock_busy"
    assert int(out.get("actual_exchange_writes") or 0) == 0
    release.set()
    personal.join(timeout=2)
    assert not personal.is_alive()
    assert writes["n"] == 1


def _run_scenario_b(lock_env, monkeypatch, hold_s: float) -> None:
    from research_charts.hlm_autonomous_worker_v1 import reconcile_owned_session

    sym, sid = "DOGEUSDT", f"hlm-baseline-scenario-b-{int(hold_s)}"
    _save_pending(sym, sid, lock_env["paths"])
    probe: _ProbeLock = lock_env["probe"]
    entered = threading.Event()
    worker_done = threading.Event()
    amend_done = threading.Event()
    worker_box: dict[str, Any] = {}
    amend_box: dict[str, Any] = {}
    writes = {"n": 0}

    def _slow_pending(**kwargs):
        entered.set()
        assert probe.blocked.wait(timeout=5), "amend did not block while worker held the lock"
        time.sleep(hold_s)
        return {"ok": True, "actual_exchange_writes": 0, "promoted_to_real_session": False}

    import research_charts.hlm_autonomous_worker_v1 as worker_mod
    import research_charts.hlm_live_pending_entry_v1 as pending

    audits: list[dict[str, Any]] = []
    monkeypatch.setattr(pending, "reconcile_pending_entry_session", _slow_pending)
    monkeypatch.setattr(
        worker_mod,
        "append_audit_event",
        lambda **kwargs: audits.append(dict(kwargs.get("payload") or {})),
    )

    def _worker() -> None:
        try:
            worker_box["out"] = reconcile_owned_session(sym, sid, exec_root=lock_env["paths"]["real_exec"])
        except Exception as exc:  # noqa: BLE001 — surfaced by the assertion below
            worker_box["error"] = exc
        worker_done.set()

    def _amend() -> None:
        try:
            with entry_amend_timing_scope(drag_id=f"scenario-b-{hold_s}") as timing:
                request_t0 = time.monotonic()
                with serialized_setup(sym, sid, blocking=True):
                    acquired_t = time.monotonic()
                    transport_t0 = time.monotonic()
                    time.sleep(MOCK_TRANSPORT_S)
                    transport_ms = (time.monotonic() - transport_t0) * 1000.0
                    writes["n"] += 1
                    post_lock_ms = (time.monotonic() - acquired_t) * 1000.0
                total_ms = (time.monotonic() - request_t0) * 1000.0
                payload = timing.to_dict()
                amend_box["row"] = {
                    "request_to_lock_ms": round((acquired_t - request_t0) * 1000.0, 2),
                    "setup_lock_wait_ms": payload["setup_lock_wait_ms"],
                    "exchange_transport_ms": round(transport_ms, 2),
                    "post_lock_amend_ms": round(post_lock_ms, 2),
                    "total_http_ms": round(total_ms, 2),
                    "amend_exchange_writes": writes["n"],
                }
        except Exception as exc:  # noqa: BLE001
            amend_box["error"] = exc
        finally:
            amend_done.set()

    threading.Thread(target=_worker, daemon=True).start()
    assert entered.wait(timeout=5)
    threading.Thread(target=_amend, daemon=True).start()
    assert worker_done.wait(timeout=hold_s + 8)
    assert amend_done.wait(timeout=5)
    assert "error" not in worker_box, worker_box.get("error")
    assert "error" not in amend_box, amend_box.get("error")
    out = worker_box["out"]
    assert out.get("reconcile_deferred") is None
    assert int(out.get("actual_exchange_writes") or 0) == 0
    assert writes["n"] == 1
    row = amend_box["row"]
    target_ms = hold_s * 1000.0
    assert abs(row["setup_lock_wait_ms"] - target_ms) < 750.0
    assert row["setup_lock_wait_ms"] < target_ms * 2
    assert abs(row["request_to_lock_ms"] - row["setup_lock_wait_ms"]) < 50.0
    assert 30.0 <= row["exchange_transport_ms"] <= 80.0
    assert row["post_lock_amend_ms"] < 200.0
    assert row["total_http_ms"] < target_ms + 1000.0
    assert out.get("pending_entry_reconcile") is not None
    holds = [float((row.get("meta") or {}).get("setup_lock_hold_ms")) for row in audits if (row.get("meta") or {}).get("setup_lock_hold_ms") is not None]
    assert holds, audits
    worker_hold_ms = holds[-1]
    assert worker_hold_ms + 50.0 >= target_ms
    _record(
        {
            "scenario": "B",
            "hold_target_s": hold_s,
            "worker_setup_lock_hold_ms": worker_hold_ms,
            "worker_actual_exchange_writes": int(out.get("actual_exchange_writes") or 0),
            **row,
            "production_free_lock_http_ms_not_this_measurement": "1334-1347",
        }
    )


@pytest.mark.parametrize("hold_s", [4.0, 11.0])
def test_scenario_b_worker_holds_lock_amend_waits_then_runs_once(lock_env, monkeypatch, hold_s):
    _run_scenario_b(lock_env, monkeypatch, hold_s)


def test_scenario_c_priority_ws_fill_blocks_then_processes(lock_env, monkeypatch):
    from research_charts.hlm_autonomous_worker_v1 import reconcile_owned_session

    sym, sid = "DOGEUSDT", "hlm-baseline-scenario-c"
    _save_pending(sym, sid, lock_env["paths"])
    probe: _ProbeLock = lock_env["probe"]
    release = threading.Event()
    calls = {"n": 0}

    def _pending(**kwargs):
        calls["n"] += 1
        calls["priority"] = kwargs.get("priority_ws_fill")
        return {"ok": True, "actual_exchange_writes": 0, "promoted_to_real_session": False, "long_qty_probe": "1"}

    import research_charts.hlm_live_pending_entry_v1 as pending

    monkeypatch.setattr(pending, "reconcile_pending_entry_session", _pending)

    held = threading.Event()

    def _holder() -> None:
        assert probe.acquire(blocking=True)
        held.set()
        try:
            assert probe.blocked.wait(timeout=5)
        finally:
            release.wait(timeout=5)
            probe.release()

    done = threading.Event()
    box: dict[str, Any] = {}

    def _priority() -> None:
        try:
            box["out"] = reconcile_owned_session(
                sym,
                sid,
                wake_hint={"exec_id": "exec-baseline-c", "symbol": sym, "live_setup_id": sid},
                exec_root=lock_env["paths"]["real_exec"],
            )
        except Exception as exc:  # noqa: BLE001
            box["error"] = exc
        done.set()

    holder = threading.Thread(target=_holder, daemon=True)
    holder.start()
    assert held.wait(timeout=2)
    threading.Thread(target=_priority, daemon=True).start()
    assert probe.blocked.wait(timeout=5)
    assert not done.is_set()
    assert calls["n"] == 0
    release.set()
    assert done.wait(timeout=5)
    assert "error" not in box, box.get("error")
    out = box["out"]
    assert out.get("reconcile_deferred") is None
    assert calls["n"] == 1
    assert calls["priority"] is True
    assert int(out.get("actual_exchange_writes") or 0) == 0
    _record({"scenario": "C", "priority_ws_fill": True, "processed_once": True, "actual_exchange_writes": 0})


def test_scenario_d_uncontended_amend_mock_baseline(lock_env):
    sym, sid = "DOGEUSDT", "hlm-baseline-scenario-d"
    writes = {"n": 0}
    with entry_amend_timing_scope(drag_id="scenario-d") as timing:
        request_t0 = time.monotonic()
        with serialized_setup(sym, sid, blocking=True):
            acquired_t = time.monotonic()
            transport_t0 = time.monotonic()
            time.sleep(MOCK_TRANSPORT_S)
            transport_ms = (time.monotonic() - transport_t0) * 1000.0
            writes["n"] += 1
            post_lock_ms = (time.monotonic() - acquired_t) * 1000.0
        total_ms = (time.monotonic() - request_t0) * 1000.0
        payload = timing.to_dict()
    row = {
        "scenario": "D",
        "request_to_lock_ms": round((acquired_t - request_t0) * 1000.0, 2),
        "setup_lock_wait_ms": payload["setup_lock_wait_ms"],
        "setup_lock_hold_ms": None,
        "exchange_transport_ms": round(transport_ms, 2),
        "post_lock_amend_ms": round(post_lock_ms, 2),
        "total_http_ms": round(total_ms, 2),
        "amend_exchange_writes": writes["n"],
        "mock_transport_sleep_s": MOCK_TRANSPORT_S,
        "production_free_lock_http_ms_not_this_measurement": "1334-1347",
    }
    assert writes["n"] == 1
    assert row["setup_lock_wait_ms"] is not None
    assert row["setup_lock_wait_ms"] < 50.0
    assert row["request_to_lock_ms"] < 50.0
    assert 30.0 <= row["exchange_transport_ms"] <= 80.0
    assert row["total_http_ms"] < 200.0
    assert row["total_http_ms"] < 1334.0
    _record(row)
