"""Cooperative single-yield tests. Mock transports only.

Ordering uses events. The 4 s and 11 s figures are monotonic sleeps started
after the personal amend is registered, split across two real periodic
phases: pending-entry reconcile, then the later position read. They are not
the production free-lock HTTP wall of 1334–1347 ms.
"""

from __future__ import annotations

import json
import statistics
import threading
import time
from typing import Any

import pytest

from research_charts.hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
from research_charts.hlm_live_real_store_v1 import load_real_session, save_real_session
from research_charts.hlm_live_store_v1 import save_preview
from research_charts.hlm_setup_cooperative_yield_v1 import (
    cancel_personal_amend,
    cooperative_yield_enabled,
    note_periodic_yield_boundary,
    pending_personal_amend_ids,
    personal_amend_lock,
    personal_amend_pending,
    protected_exchange_section,
    set_reacquire_hook_for_tests,
    yield_wait_timeout_s,
)
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation

_KINDS = (
    "entry_limit",
    "hedge_native_trigger",
    "partial_tp_native_trigger",
    "rehedge_native_trigger",
    "close_rest_native_trigger",
)


@pytest.fixture
def env(tmp_path, monkeypatch):
    paths = apply_hlm_test_isolation(monkeypatch, tmp_path / "iso")
    monkeypatch.setenv("HLM_LIVE_PREVIEW_ENABLED", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setenv("HLM_ALLOW_STATE_WRITES", "1")
    monkeypatch.setenv("HLM_AUTONOMOUS_OBSERVE_ONLY", "1")
    monkeypatch.setenv("HLM_AUTONOMOUS_WORKER_ENABLED", "0")
    import research_charts.hlm_live_real_execution_v1 as execution

    calls = {"positions": 0}

    def _positions(self, *, symbol: str) -> dict[str, Any]:
        calls["positions"] += 1
        return {"ok": True, "symbol": symbol, "actual_exchange_writes": 0, "mocked": True}

    monkeypatch.setattr(execution.HlmLiveRealExecutor, "reconcile_positions", _positions)
    return {"paths": paths, "calls": calls, "monkeypatch": monkeypatch}


def _save(sym: str, sid: str, paths: dict, **extra: Any) -> None:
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
    doc = {
        "symbol": sym,
        "live_setup_id": sid,
        "entry_submit_status": "EXCHANGE_ACCEPTED",
        "entry_order_link_generation": 15,
        "pending_entry_session_active": True,
        "real_session_active": False,
        "order_map": {LIVE_ENTRY_REF: {"order_id": "oid-p2", "order_link_id": "h:test:g15"}},
        "trigger_price": "0.04790",
    }
    doc.update(extra)
    save_real_session(doc, root=paths["real_exec"])


def _patch_pending(monkeypatch, fn):
    import research_charts.hlm_live_pending_entry_v1 as pending

    monkeypatch.setattr(pending, "reconcile_pending_entry_session", fn)


def _amend(sym: str, sid: str, *, kind: str, hold_s: float, box: dict, writes: dict, order: list | None = None) -> None:
    t0 = time.monotonic()
    try:
        with personal_amend_lock(sym, sid, kind=kind) as req:
            box["acquired"] = req.acquired
            box["reason"] = req.blocked_reason
            box["request_id"] = req.request_id
            if not req.acquired:
                return
            box["lock_acquired_mono"] = time.monotonic()
            box["request_to_lock_ms"] = round((box["lock_acquired_mono"] - t0) * 1000.0, 2)
            if order is not None:
                order.append(f"amend:{kind}:{req.request_id}")
            box["in_amend"] = True
            time.sleep(hold_s)
            box["in_amend"] = False
            writes["amend"] += 1
            box["transport_ms"] = round(hold_s * 1000.0, 2)
            box["post_lock_ms"] = box["transport_ms"]
    except Exception as exc:
        box["error"] = f"{type(exc).__name__}: {exc}"
    finally:
        box["total_ms"] = round((time.monotonic() - t0) * 1000.0, 2)
        box["done"].set()


def _run_worker(env, sym: str, sid: str) -> dict[str, Any]:
    from research_charts.hlm_autonomous_worker_v1 import reconcile_owned_session

    box: dict[str, Any] = {}

    def _call() -> None:
        try:
            box["out"] = reconcile_owned_session(sym, sid, exec_root=env["paths"]["real_exec"])
        except Exception as exc:
            box["error"] = exc

    thread = threading.Thread(target=_call, daemon=True)
    thread.start()
    box["thread"] = thread
    return box


def _record(row: dict[str, Any]) -> None:
    print("P2_BASELINE " + json.dumps(row, sort_keys=True, default=str))


def test_scenario_a_amend_holds_lock_periodic_still_defers(env):
    sym, sid = "DOGEUSDT", "hlm-p2-a"
    _save(sym, sid, env["paths"])
    holding = threading.Event()
    release = threading.Event()
    writes = {"amend": 0}

    def _personal() -> None:
        with personal_amend_lock(sym, sid, kind="hedge_native_trigger") as req:
            assert req.acquired
            holding.set()
            writes["amend"] += 1
            assert release.wait(timeout=5)

    personal = threading.Thread(target=_personal, daemon=True)
    personal.start()
    assert holding.wait(timeout=2)
    from research_charts.hlm_autonomous_worker_v1 import reconcile_owned_session

    out = reconcile_owned_session(sym, sid, exec_root=env["paths"]["real_exec"])
    assert out.get("reconcile_deferred") == "setup_lock_busy"
    assert int(out.get("actual_exchange_writes") or 0) == 0
    release.set()
    personal.join(timeout=2)
    assert writes["amend"] == 1
    _record({"scenario": "A", "worker_writes": 0, "amend_writes": 1, "deferred": out.get("reconcile_deferred")})


def _scenario_b(env, *, phase1: float, phase2: float, enabled: bool, sid: str) -> dict[str, Any]:
    sym = "DOGEUSDT"
    _save(sym, sid, env["paths"])
    monkeypatch = env["monkeypatch"]
    if not enabled:
        monkeypatch.setattr(
            "research_charts.hlm_setup_cooperative_yield_v1.cooperative_yield_enabled",
            lambda: False,
        )
    writes = {"amend": 0, "worker": 0}
    box: dict[str, Any] = {"done": threading.Event()}
    entered = threading.Event()

    def _pending(**kwargs):
        entered.set()
        deadline = time.monotonic() + 5
        while not personal_amend_pending(sym, sid):
            if time.monotonic() > deadline:
                raise AssertionError("amend was not registered during phase 1")
            time.sleep(0.005)
        time.sleep(phase1)
        return {"ok": True, "actual_exchange_writes": 0, "promoted_to_real_session": False}

    def _positions(self, *, symbol: str) -> dict[str, Any]:
        env["calls"]["positions"] += 1
        time.sleep(phase2)
        writes["worker"] += 1
        return {"ok": True, "symbol": symbol, "actual_exchange_writes": 0, "mocked": True}

    import research_charts.hlm_live_real_execution_v1 as execution

    monkeypatch.setattr(execution.HlmLiveRealExecutor, "reconcile_positions", _positions)
    _patch_pending(monkeypatch, _pending)
    worker = _run_worker(env, sym, sid)
    assert entered.wait(timeout=5)
    threading.Thread(
        target=_amend,
        args=(sym, sid),
        kwargs={"kind": "hedge_native_trigger", "hold_s": 0.04, "box": box, "writes": writes},
        daemon=True,
    ).start()
    assert box["done"].wait(timeout=phase1 + phase2 + 8)
    worker["thread"].join(timeout=phase1 + phase2 + 8)
    out = worker.get("out") or {}
    row = {
        "scenario": "B",
        "yield_enabled": enabled,
        "phase1_s": phase1,
        "phase2_s": phase2,
        "request_to_lock_ms": box.get("request_to_lock_ms"),
        "setup_lock_wait_ms": box.get("request_to_lock_ms"),
        "transport_ms": box.get("transport_ms"),
        "post_lock_ms": box.get("post_lock_ms"),
        "total_amend_ms": box.get("total_ms"),
        "worker_completion_note": "phase1 plus phase2 plus one amend hold when yield is on",
        "amend_writes": writes["amend"],
        "later_phase_writes": writes["worker"],
        "yield": out.get("cooperative_yield"),
        "continuation": out.get("continuation"),
        "error": box.get("error") or (str(worker.get("error")) if worker.get("error") else None),
    }
    _record(row)
    assert box.get("error") is None
    assert worker.get("error") is None
    assert writes["amend"] == 1
    assert writes["worker"] == 1
    wait = float(box["request_to_lock_ms"])
    full_ms = (phase1 + phase2) * 1000.0
    if enabled:
        assert wait < phase1 * 1000.0 + 1000.0
        assert wait + 400.0 < full_ms
        assert (out.get("cooperative_yield") or {}).get("boundary") == "after_pending_entry"
    else:
        assert wait > full_ms - 500.0
    return row


def test_scenario_b_four_seconds_with_and_without_yield(env):
    rows = [
        _scenario_b(env, phase1=1.5, phase2=2.5, enabled=True, sid=f"hlm-p2-b4-{i}")
        for i in range(3)
    ]
    without = _scenario_b(env, phase1=1.5, phase2=2.5, enabled=False, sid="hlm-p2-b4-off")
    waits = [float(r["setup_lock_wait_ms"]) for r in rows]
    _record(
        {
            "scenario": "B4_summary",
            "with_yield_wait_ms": waits,
            "median_ms": round(statistics.median(waits), 2),
            "max_ms": round(max(waits), 2),
            "without_yield_wait_ms": without["setup_lock_wait_ms"],
            "reduction_ms": round(float(without["setup_lock_wait_ms"]) - statistics.median(waits), 2),
        }
    )


def test_scenario_b_eleven_seconds_with_and_without_yield(env):
    with_yield = _scenario_b(env, phase1=4.0, phase2=7.0, enabled=True, sid="hlm-p2-b11-on")
    without = _scenario_b(env, phase1=4.0, phase2=7.0, enabled=False, sid="hlm-p2-b11-off")
    _record(
        {
            "scenario": "B11_summary",
            "with_yield_wait_ms": with_yield["setup_lock_wait_ms"],
            "without_yield_wait_ms": without["setup_lock_wait_ms"],
            "reduction_ms": round(float(without["setup_lock_wait_ms"]) - float(with_yield["setup_lock_wait_ms"]), 2),
        }
    )


def test_scenario_c_inflight_write_finishes_before_yield(env):
    sym, sid = "DOGEUSDT", "hlm-p2-c"
    _save(sym, sid, env["paths"])
    flags = {"write": False, "amend": False, "overlap": False}
    write_done = threading.Event()
    entered = threading.Event()
    writes = {"amend": 0, "worker": 0}
    box: dict[str, Any] = {"done": threading.Event()}

    def _pending(**kwargs):
        return {"ok": True, "actual_exchange_writes": 0, "promoted_to_real_session": False}

    def _positions(self, *, symbol: str) -> dict[str, Any]:
        n = env["calls"]["positions"]
        env["calls"]["positions"] += 1
        if n == 0:
            flags["write"] = True
            entered.set()
            deadline = time.monotonic() + 5
            while not personal_amend_pending(sym, sid):
                if time.monotonic() > deadline:
                    raise AssertionError("amend missing during write")
                time.sleep(0.005)
            time.sleep(0.2)
            flags["write"] = False
            write_done.set()
            writes["worker"] += 1
        return {"ok": True, "symbol": symbol, "actual_exchange_writes": 0, "mocked": True}

    import research_charts.hlm_live_real_execution_v1 as execution

    env["monkeypatch"].setattr(execution.HlmLiveRealExecutor, "reconcile_positions", _positions)
    _patch_pending(env["monkeypatch"], _pending)

    def _body() -> None:
        t_acq = None
        with personal_amend_lock(sym, sid, kind="hedge_native_trigger") as req:
            assert req.acquired
            t_acq = time.monotonic()
            flags["amend"] = True
            if flags["write"]:
                flags["overlap"] = True
            flags["amend"] = False
            writes["amend"] += 1
        box["after_write"] = write_done.is_set()
        box["done"].set()

    worker = _run_worker(env, sym, sid)
    assert entered.wait(timeout=5)
    threading.Thread(target=_body, daemon=True).start()
    assert box["done"].wait(timeout=5)
    worker["thread"].join(timeout=5)
    assert writes["worker"] == 1
    assert writes["amend"] == 1
    assert flags["overlap"] is False
    assert box["after_write"] is True
    _record({"scenario": "C", "overlap": False, "worker_writes": 1, "amend_writes": 1})


def test_boundary_inside_dynamic_be_section_does_not_yield(env):
    sym, sid = "DOGEUSDT", "hlm-p2-be-section"
    _save(sym, sid, env["paths"])
    seen = {"suppressed": None, "legs": 0}
    entered = threading.Event()

    def _pending(**kwargs):
        from research_charts.hlm_setup_cooperative_yield_v1 import current_periodic_yield

        assert current_periodic_yield() is not None
        entered.set()
        deadline = time.monotonic() + 5
        while not personal_amend_pending(sym, sid):
            if time.monotonic() > deadline:
                raise AssertionError("amend missing")
            time.sleep(0.005)
        with protected_exchange_section("dynamic_be_legs"):
            seen["legs"] = 2
            seen["suppressed"] = note_periodic_yield_boundary("inside_dynamic_be_legs")
        return {"ok": True, "actual_exchange_writes": 2, "promoted_to_real_session": False}

    _patch_pending(env["monkeypatch"], _pending)
    writes = {"amend": 0}
    box: dict[str, Any] = {"done": threading.Event()}
    worker = _run_worker(env, sym, sid)
    assert entered.wait(timeout=5)
    threading.Thread(
        target=_amend,
        args=(sym, sid),
        kwargs={"kind": "hedge_native_trigger", "hold_s": 0.02, "box": box, "writes": writes},
        daemon=True,
    ).start()
    assert box["done"].wait(timeout=5)
    worker["thread"].join(timeout=5)
    assert seen["suppressed"] is None
    assert seen["legs"] == 2
    assert writes["amend"] == 1
    out = worker["out"]
    assert int(out.get("actual_exchange_writes") or 0) == 2
    assert (out.get("cooperative_yield") or {}).get("boundary") == "after_pending_entry"


def test_scenario_d_priority_ws_runs_during_yield_gap(env):
    sym, sid = "DOGEUSDT", "hlm-p2-d"
    _save(sym, sid, env["paths"])
    amend_holding = threading.Event()
    release_amend = threading.Event()
    entered = threading.Event()
    writes = {"amend": 0}

    class _Probe:
        def __init__(self) -> None:
            self._lock = threading.RLock()
            self.blocked = threading.Event()

        def acquire(self, blocking: bool = True, timeout: float = -1) -> bool:
            if not blocking:
                return bool(self._lock.acquire(blocking=False))
            if self._lock.acquire(blocking=False):
                return True
            self.blocked.set()
            return bool(self._lock.acquire(blocking=True))

        def release(self) -> None:
            self._lock.release()

    probe = _Probe()
    import research_charts.hlm_live_worker_queue_v1 as queue

    env["monkeypatch"].setattr(queue, "lock_for", lambda symbol, live_setup_id: probe)

    calls = {"n": 0}

    def _pending(**kwargs):
        calls["n"] += 1
        if calls["n"] == 1:
            entered.set()
            deadline = time.monotonic() + 5
            while not personal_amend_pending(sym, sid):
                if time.monotonic() > deadline:
                    raise AssertionError("amend missing")
                time.sleep(0.005)
        return {"ok": True, "actual_exchange_writes": 0, "promoted_to_real_session": False}

    _patch_pending(env["monkeypatch"], _pending)

    def _personal() -> None:
        with personal_amend_lock(sym, sid, kind="partial_tp_native_trigger") as req:
            assert req.acquired
            amend_holding.set()
            assert release_amend.wait(timeout=5)
            writes["amend"] += 1

    def _ws() -> None:
        from research_charts.hlm_autonomous_worker_v1 import reconcile_owned_session

        out = reconcile_owned_session(
            sym,
            sid,
            wake_hint={"exec_id": "exec-p2-d", "correlation_id": "ws-d"},
            exec_root=env["paths"]["real_exec"],
        )
        ws_box["out"] = out
        doc = load_real_session(sym, sid, root=env["paths"]["real_exec"]) or {}
        doc["ws_fill_applied"] = True
        save_real_session(doc, root=env["paths"]["real_exec"])

    ws_box: dict[str, Any] = {}
    worker = _run_worker(env, sym, sid)
    assert entered.wait(timeout=5)
    threading.Thread(target=_personal, daemon=True).start()
    assert amend_holding.wait(timeout=5)
    ws_thread = threading.Thread(target=_ws, daemon=True)
    ws_thread.start()
    assert probe.blocked.wait(timeout=5)
    release_amend.set()
    ws_thread.join(timeout=5)
    worker["thread"].join(timeout=5)
    assert ws_box["out"].get("reconcile_deferred") != "setup_lock_busy"
    assert (ws_box["out"].get("worker_tick") or {}).get("priority_ws_fill") or ws_box["out"].get("ok") is True
    doc = load_real_session(sym, sid, root=env["paths"]["real_exec"]) or {}
    assert doc.get("ws_fill_applied") is True
    assert writes["amend"] == 1
    phase2 = load_real_session(sym, sid, root=env["paths"]["real_exec"]) or {}
    assert phase2.get("ws_fill_applied") is True
    _record({"scenario": "D", "ws_deferred": ws_box["out"].get("reconcile_deferred"), "ws_fill": True})


def test_scenario_e_pre_yield_trigger_is_not_replayed(env):
    sym, sid = "DOGEUSDT", "hlm-p2-e"
    _save(sym, sid, env["paths"])
    entered = threading.Event()
    seen: dict[str, Any] = {}

    def _pending(**kwargs):
        entered.set()
        deadline = time.monotonic() + 5
        while not personal_amend_pending(sym, sid):
            if time.monotonic() > deadline:
                raise AssertionError("amend missing")
            time.sleep(0.005)
        return {"ok": True, "actual_exchange_writes": 0, "promoted_to_real_session": False}

    def _positions(self, *, symbol: str) -> dict[str, Any]:
        doc = load_real_session(sym, sid, root=env["paths"]["real_exec"]) or {}
        seen["trigger"] = doc.get("trigger_price")
        if seen["trigger"] == "0.04810":
            seen["writes"] = 0
        else:
            seen["writes"] = 1
        return {"ok": True, "symbol": symbol, "actual_exchange_writes": 0, "mocked": True}

    import research_charts.hlm_live_real_execution_v1 as execution

    env["monkeypatch"].setattr(execution.HlmLiveRealExecutor, "reconcile_positions", _positions)
    _patch_pending(env["monkeypatch"], _pending)

    def _personal() -> None:
        with personal_amend_lock(sym, sid, kind="hedge_native_trigger") as req:
            assert req.acquired
            doc = load_real_session(sym, sid, root=env["paths"]["real_exec"]) or {}
            doc["trigger_price"] = "0.04810"
            save_real_session(doc, root=env["paths"]["real_exec"])

    worker = _run_worker(env, sym, sid)
    assert entered.wait(timeout=5)
    threading.Thread(target=_personal, daemon=True).start()
    worker["thread"].join(timeout=5)
    assert seen["trigger"] == "0.04810"
    assert seen["writes"] == 0
    _record({"scenario": "E", "submitted_trigger": seen["trigger"], "stale_writes": 0})


def test_scenario_f_manual_override_blocks_automatic_write(env):
    sym, sid = "DOGEUSDT", "hlm-p2-f"
    _save(sym, sid, env["paths"], real_session_active=True, pending_entry_session_active=True)
    entered = threading.Event()
    decision: dict[str, Any] = {}

    def _pending(**kwargs):
        entered.set()
        deadline = time.monotonic() + 5
        while not personal_amend_pending(sym, sid):
            if time.monotonic() > deadline:
                raise AssertionError("amend missing")
            time.sleep(0.005)
        return {"ok": True, "actual_exchange_writes": 0, "promoted_to_real_session": False}

    def _positions(self, *, symbol: str) -> dict[str, Any]:
        from research_charts.hlm_live_real_exit_lifecycle_v1 import manual_override_map

        doc = load_real_session(sym, sid, root=env["paths"]["real_exec"]) or {}
        overrides = manual_override_map(doc)
        decision["overrides"] = overrides
        decision["automatic_writes"] = 0 if overrides.get("long_tp") else 1
        return {"ok": True, "symbol": symbol, "actual_exchange_writes": 0, "mocked": True}

    import research_charts.hlm_live_real_execution_v1 as execution

    env["monkeypatch"].setattr(execution.HlmLiveRealExecutor, "reconcile_positions", _positions)
    _patch_pending(env["monkeypatch"], _pending)

    def _personal() -> None:
        with personal_amend_lock(sym, sid, kind="entry_limit") as req:
            assert req.acquired
            doc = load_real_session(sym, sid, root=env["paths"]["real_exec"]) or {}
            doc["manual_exit_overrides"] = {"long_tp": "0.04850"}
            save_real_session(doc, root=env["paths"]["real_exec"])

    worker = _run_worker(env, sym, sid)
    assert entered.wait(timeout=5)
    threading.Thread(target=_personal, daemon=True).start()
    worker["thread"].join(timeout=5)
    assert decision["overrides"].get("long_tp") == "0.04850"
    assert decision["automatic_writes"] == 0
    _record({"scenario": "F", "automatic_writes": 0, "override": "0.04850"})


def test_scenario_g_one_yield_and_no_lost_request(env):
    sym, sid = "DOGEUSDT", "hlm-p2-g"
    _save(sym, sid, env["paths"])
    entered = threading.Event()
    order: list[str] = []
    order_lock = threading.Lock()
    writes = {"amend": 0, "worker": 0}

    def _pending(**kwargs):
        entered.set()
        deadline = time.monotonic() + 5
        while len(pending_personal_amend_ids(sym, sid)) < 3:
            if time.monotonic() > deadline:
                raise AssertionError(f"pending={pending_personal_amend_ids(sym, sid)}")
            time.sleep(0.005)
        return {"ok": True, "actual_exchange_writes": 0, "promoted_to_real_session": False}

    def _positions(self, *, symbol: str) -> dict[str, Any]:
        with order_lock:
            order.append("worker-phase2")
        writes["worker"] += 1
        time.sleep(0.05)
        return {"ok": True, "symbol": symbol, "actual_exchange_writes": 0, "mocked": True}

    import research_charts.hlm_live_real_execution_v1 as execution

    env["monkeypatch"].setattr(execution.HlmLiveRealExecutor, "reconcile_positions", _positions)
    _patch_pending(env["monkeypatch"], _pending)
    boxes = []
    worker = _run_worker(env, sym, sid)
    assert entered.wait(timeout=5)
    threads = []
    for kind in ("hedge_native_trigger", "rehedge_native_trigger", "close_rest_native_trigger"):
        box: dict[str, Any] = {"done": threading.Event()}
        boxes.append(box)
        thread = threading.Thread(
            target=_amend,
            args=(sym, sid),
            kwargs={"kind": kind, "hold_s": 0.03, "box": box, "writes": writes, "order": order},
            daemon=True,
        )
        threads.append(thread)
        thread.start()
    for box in boxes:
        assert box["done"].wait(timeout=5)
    worker["thread"].join(timeout=5)
    for thread in threads:
        thread.join(timeout=1)
    assert writes["amend"] == 3
    assert writes["worker"] == 1
    assert not personal_amend_pending(sym, sid)
    assert order[0].startswith("amend:")
    assert "worker-phase2" in order
    # The handoff runs one amend before phase 2. The others follow the worker.
    assert order.index("worker-phase2") == 1
    out = worker["out"]
    assert (out.get("cooperative_yield") or {}).get("boundary") == "after_pending_entry"
    _record({"scenario": "G", "order": order, "amend_writes": 3, "yields": 1})


def test_scenario_h_timeout_cancel_exception_and_reacquire(env, monkeypatch):
    sym, sid = "DOGEUSDT", "hlm-p2-h-timeout"
    _save(sym, sid, env["paths"])
    monkeypatch.setattr(
        "research_charts.hlm_setup_cooperative_yield_v1.yield_wait_timeout_s",
        lambda: 0.15,
    )
    entered = threading.Event()
    release_amend = threading.Event()

    def _pending(**kwargs):
        entered.set()
        deadline = time.monotonic() + 5
        while not personal_amend_pending(sym, sid):
            if time.monotonic() > deadline:
                raise AssertionError("amend missing")
            time.sleep(0.005)
        return {"ok": True, "actual_exchange_writes": 0, "promoted_to_real_session": False}

    positions = {"n": 0}

    def _positions(self, *, symbol: str) -> dict[str, Any]:
        positions["n"] += 1
        return {"ok": True, "symbol": symbol, "actual_exchange_writes": 0, "mocked": True}

    import research_charts.hlm_live_real_execution_v1 as execution

    monkeypatch.setattr(execution.HlmLiveRealExecutor, "reconcile_positions", _positions)
    _patch_pending(monkeypatch, _pending)

    def _slow() -> None:
        with personal_amend_lock(sym, sid, kind="hedge_native_trigger") as req:
            assert req.acquired
            assert release_amend.wait(timeout=5)

    worker = _run_worker(env, sym, sid)
    assert entered.wait(timeout=5)
    amend = threading.Thread(target=_slow, daemon=True)
    amend.start()
    worker["thread"].join(timeout=5)
    out = worker["out"]
    assert out.get("yield_recovery") == "amend_wait_timeout"
    assert out.get("continuation") == "safe_reconcile_recovery"
    assert positions["n"] == 0
    release_amend.set()
    amend.join(timeout=2)
    assert not personal_amend_pending(sym, sid)
    from research_charts.hlm_live_worker_queue_v1 import lock_for

    lock = lock_for(sym, sid)
    assert lock.acquire(blocking=False)
    lock.release()

    # Cancellation removes the request before the handoff.
    sid2 = "hlm-p2-h-cancel"
    _save(sym, sid2, env["paths"])
    entered2 = threading.Event()

    def _pending2(**kwargs):
        entered2.set()
        deadline = time.monotonic() + 5
        while not personal_amend_pending(sym, sid2):
            if time.monotonic() > deadline:
                raise AssertionError("cancel target missing")
            time.sleep(0.005)
        cancel_personal_amend(sym, sid2, pending_personal_amend_ids(sym, sid2)[0])
        return {"ok": True, "actual_exchange_writes": 0, "promoted_to_real_session": False}

    _patch_pending(monkeypatch, _pending2)
    box: dict[str, Any] = {"done": threading.Event()}
    writes = {"amend": 0}
    worker2 = _run_worker(env, sym, sid2)
    assert entered2.wait(timeout=5)
    threading.Thread(
        target=_amend,
        args=(sym, sid2),
        kwargs={"kind": "entry_limit", "hold_s": 0.0, "box": box, "writes": writes},
        daemon=True,
    ).start()
    assert box["done"].wait(timeout=5)
    worker2["thread"].join(timeout=5)
    assert box["acquired"] is False
    assert writes["amend"] == 0
    assert not personal_amend_pending(sym, sid2)

    # Amend exception still clears the request and lets the worker continue.
    sid3 = "hlm-p2-h-exc"
    _save(sym, sid3, env["paths"])
    entered3 = threading.Event()

    def _pending3(**kwargs):
        entered3.set()
        deadline = time.monotonic() + 5
        while not personal_amend_pending(sym, sid3):
            if time.monotonic() > deadline:
                raise AssertionError("amend missing")
            time.sleep(0.005)
        return {"ok": True, "actual_exchange_writes": 0, "promoted_to_real_session": False}

    _patch_pending(monkeypatch, _pending3)
    positions["n"] = 0
    boom_box: dict[str, Any] = {}

    def _boom() -> None:
        try:
            with personal_amend_lock(sym, sid3, kind="rehedge_native_trigger") as req:
                assert req.acquired
                raise RuntimeError("amend blew up")
        except RuntimeError as exc:
            boom_box["error"] = exc

    worker3 = _run_worker(env, sym, sid3)
    assert entered3.wait(timeout=5)
    boom = threading.Thread(target=_boom, daemon=True)
    boom.start()
    boom.join(timeout=5)
    worker3["thread"].join(timeout=5)
    assert isinstance(boom_box.get("error"), RuntimeError)
    assert not personal_amend_pending(sym, sid3)
    assert positions["n"] == 1

    # Reacquire failure aborts continuation and does not keep the lock.
    sid4 = "hlm-p2-h-re"
    _save(sym, sid4, env["paths"])
    entered4 = threading.Event()

    def _pending4(**kwargs):
        entered4.set()
        deadline = time.monotonic() + 5
        while not personal_amend_pending(sym, sid4):
            if time.monotonic() > deadline:
                raise AssertionError("amend missing")
            time.sleep(0.005)
        return {"ok": True, "actual_exchange_writes": 0, "promoted_to_real_session": False}

    _patch_pending(monkeypatch, _pending4)
    positions["n"] = 0
    set_reacquire_hook_for_tests(lambda: False)
    try:
        box4: dict[str, Any] = {"done": threading.Event()}
        writes4 = {"amend": 0}
        worker4 = _run_worker(env, sym, sid4)
        assert entered4.wait(timeout=5)
        threading.Thread(
            target=_amend,
            args=(sym, sid4),
            kwargs={"kind": "close_rest_native_trigger", "hold_s": 0.01, "box": box4, "writes": writes4},
            daemon=True,
        ).start()
        assert box4["done"].wait(timeout=5)
        worker4["thread"].join(timeout=5)
        assert worker4["out"].get("yield_recovery") == "reacquire_failed"
        assert positions["n"] == 0
        assert not personal_amend_pending(sym, sid4)
        lock4 = lock_for(sym, sid4)
        assert lock4.acquire(blocking=False)
        lock4.release()
    finally:
        set_reacquire_hook_for_tests(None)

    # Worker exception while an amend is waiting does not leak the lock.
    sid5 = "hlm-p2-h-worker"
    _save(sym, sid5, env["paths"])
    entered5 = threading.Event()

    def _pending5(**kwargs):
        entered5.set()
        deadline = time.monotonic() + 5
        while not personal_amend_pending(sym, sid5):
            if time.monotonic() > deadline:
                raise AssertionError("amend missing")
            time.sleep(0.005)
        raise RuntimeError("worker phase failed")

    _patch_pending(monkeypatch, _pending5)
    box5: dict[str, Any] = {"done": threading.Event()}
    writes5 = {"amend": 0}
    worker5 = _run_worker(env, sym, sid5)
    assert entered5.wait(timeout=5)
    threading.Thread(
        target=_amend,
        args=(sym, sid5),
        kwargs={"kind": "hedge_native_trigger", "hold_s": 0.01, "box": box5, "writes": writes5},
        daemon=True,
    ).start()
    assert box5["done"].wait(timeout=5)
    worker5["thread"].join(timeout=5)
    assert isinstance(worker5.get("error"), RuntimeError)
    assert writes5["amend"] == 1
    assert not personal_amend_pending(sym, sid5)
    lock5 = lock_for(sym, sid5)
    assert lock5.acquire(blocking=False)
    lock5.release()
    _record({"scenario": "H", "timeout": "amend_wait_timeout", "reacquire": "reacquire_failed", "cancel_writes": 0})


@pytest.mark.parametrize(
    "mutation,expect_stop",
    [
        ({"real_session_active": False, "pending_entry_session_active": False}, True),
        ({"setup_completed": True}, True),
        ({"trade_lifecycle_status": "terminated"}, True),
        ({"hedge_state": "HEDGE_FILLED"}, False),
        ({"position_flat": True}, False),
    ],
)
def test_scenario_i_reload_after_yield(env, mutation, expect_stop):
    sym, sid = "DOGEUSDT", "hlm-p2-i-" + "-".join(mutation.keys())
    _save(sym, sid, env["paths"])
    entered = threading.Event()
    seen: dict[str, Any] = {"positions": 0}

    def _pending(**kwargs):
        entered.set()
        deadline = time.monotonic() + 5
        while not personal_amend_pending(sym, sid):
            if time.monotonic() > deadline:
                raise AssertionError("amend missing")
            time.sleep(0.005)
        return {"ok": True, "actual_exchange_writes": 0, "promoted_to_real_session": False}

    def _positions(self, *, symbol: str) -> dict[str, Any]:
        seen["positions"] += 1
        doc = load_real_session(sym, sid, root=env["paths"]["real_exec"]) or {}
        seen["doc"] = {k: doc.get(k) for k in mutation}
        return {"ok": True, "symbol": symbol, "actual_exchange_writes": 0, "mocked": True}

    import research_charts.hlm_live_real_execution_v1 as execution

    env["monkeypatch"].setattr(execution.HlmLiveRealExecutor, "reconcile_positions", _positions)
    _patch_pending(env["monkeypatch"], _pending)

    def _personal() -> None:
        with personal_amend_lock(sym, sid, kind="hedge_native_trigger") as req:
            assert req.acquired
            doc = load_real_session(sym, sid, root=env["paths"]["real_exec"]) or {}
            doc.update(mutation)
            save_real_session(doc, root=env["paths"]["real_exec"])

    worker = _run_worker(env, sym, sid)
    assert entered.wait(timeout=5)
    threading.Thread(target=_personal, daemon=True).start()
    worker["thread"].join(timeout=5)
    if expect_stop:
        assert worker["out"].get("session_closed_during_yield") is True
        assert seen["positions"] == 0
    else:
        assert seen["positions"] == 1
        for key, value in mutation.items():
            assert seen["doc"][key] == value


@pytest.mark.parametrize(
    "kind,price_field,new_price",
    [
        ("entry_limit", "entry_limit_price", "0.04800"),
        ("hedge_native_trigger", "trigger_price", "0.04810"),
        ("partial_tp_native_trigger", "partial_tp_trigger", "0.04770"),
        ("rehedge_native_trigger", "rehedge_trigger", "0.04720"),
        ("close_rest_native_trigger", "close_rest_trigger", "0.04840"),
    ],
)
def test_scenario_j_long_and_short_kinds_refresh(env, kind, price_field, new_price):
    sym, sid = "DOGEUSDT", "hlm-p2-j-" + kind
    _save(sym, sid, env["paths"])
    entered = threading.Event()
    seen: dict[str, Any] = {}

    def _pending(**kwargs):
        entered.set()
        deadline = time.monotonic() + 5
        while not personal_amend_pending(sym, sid):
            if time.monotonic() > deadline:
                raise AssertionError("amend missing")
            time.sleep(0.005)
        return {"ok": True, "actual_exchange_writes": 0, "promoted_to_real_session": False}

    def _positions(self, *, symbol: str) -> dict[str, Any]:
        doc = load_real_session(sym, sid, root=env["paths"]["real_exec"]) or {}
        seen["price"] = doc.get(price_field)
        seen["stale"] = doc.get(price_field) == "0.04790"
        return {"ok": True, "symbol": symbol, "actual_exchange_writes": 0, "mocked": True}

    import research_charts.hlm_live_real_execution_v1 as execution

    env["monkeypatch"].setattr(execution.HlmLiveRealExecutor, "reconcile_positions", _positions)
    _patch_pending(env["monkeypatch"], _pending)

    def _personal() -> None:
        with personal_amend_lock(sym, sid, kind=kind) as req:
            assert req.acquired
            doc = load_real_session(sym, sid, root=env["paths"]["real_exec"]) or {}
            doc[price_field] = new_price
            save_real_session(doc, root=env["paths"]["real_exec"])

    worker = _run_worker(env, sym, sid)
    assert entered.wait(timeout=5)
    threading.Thread(target=_personal, daemon=True).start()
    worker["thread"].join(timeout=5)
    assert seen["price"] == new_price
    assert seen["stale"] is False
    meta = worker["out"].get("cooperative_yield") or {}
    assert meta.get("selected_kind") == kind
    assert cooperative_yield_enabled() is True
    assert yield_wait_timeout_s() == 30.0


def test_native_amend_modules_register_personal_kinds():
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    expected = {
        "hlm_live_hedge_native_trigger_amend_v1.py": "hedge_native_trigger",
        "hlm_live_partial_tp_native_amend_v1.py": "partial_tp_native_trigger",
        "hlm_live_rehedge_native_amend_v1.py": "rehedge_native_trigger",
        "hlm_live_close_rest_native_amend_v1.py": "close_rest_native_trigger",
        "hlm_live_initial_long_tp_operator_amend_v1.py": "initial_long_tp_operator",
        "hlm_live_real_session_v1.py": "entry_limit",
    }
    for name, kind in expected.items():
        text = (root / name).read_text()
        assert f'kind="{kind}"' in text
        assert "personal_amend_lock" in text
