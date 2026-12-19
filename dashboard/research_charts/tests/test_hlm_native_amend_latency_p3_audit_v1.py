"""P3 audit of the real periodic yield checkpoints.

Production component times are the 2026-12-10 evidence. Sleeps here are a
scaled reconstruction of that phase order. They are not Bybit calls and they
are not the production free-lock wall of 1334-1347 ms.
"""

from __future__ import annotations

import threading
import time
from decimal import Decimal
from typing import Any

import pytest

from research_charts.hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
from research_charts.hlm_live_real_store_v1 import load_real_session, save_real_session
from research_charts.hlm_live_store_v1 import save_preview
from research_charts.hlm_setup_cooperative_yield_v1 import (
    note_periodic_yield_boundary,
    personal_amend_lock,
    personal_amend_pending,
)
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation

PRODUCTION_MS = {
    "flat_snapshot": 1195,
    "position_confirmation": 454,
    "open_order_fetch": 1641,
    "four_exchange_writes": 1328,
    "one_order_realtime": 373,
    "lock_hold": 11403,
}
SCALE = 0.02


def _ms(name: str) -> float:
    return PRODUCTION_MS[name] * SCALE / 1000.0


@pytest.fixture(autouse=True)
def _reset_cooperative_yield_states():
    import research_charts.hlm_setup_cooperative_yield_v1 as yield_state

    yield_state._STATES.clear()
    yield


@pytest.fixture
def env(tmp_path, monkeypatch):
    paths = apply_hlm_test_isolation(monkeypatch, tmp_path / "iso")
    from research_charts.hlm_reconciliation_runtime_shim_v1 import _wire_reconciliation_runtime_ports

    _wire_reconciliation_runtime_ports()
    monkeypatch.setenv("HLM_TEST_ALLOW_EXCHANGE_MOCK", "1")
    monkeypatch.setenv("HLM_LIVE_PREVIEW_ENABLED", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setenv("HLM_ALLOW_STATE_WRITES", "1")
    monkeypatch.setenv("HLM_AUTONOMOUS_OBSERVE_ONLY", "0")
    monkeypatch.setenv("HLM_AUTONOMOUS_WORKER_ENABLED", "0")
    monkeypatch.setenv("HLM_HEDGE_EXECUTION_ENABLED", "1")
    import research_charts.hlm_setup_cooperative_yield_v1 as yield_mod

    boundaries: list[str] = []
    yielded: list[str] = []
    real = yield_mod.note_periodic_yield_boundary

    def _spy(boundary: str, **kwargs: Any):
        boundaries.append(boundary)
        result = real(boundary, **kwargs)
        if result:
            yielded.append(boundary)
        return result

    monkeypatch.setattr(yield_mod, "note_periodic_yield_boundary", _spy)
    return {"paths": paths, "monkeypatch": monkeypatch, "boundaries": boundaries, "yielded": yielded}


def _save(paths: dict, sid: str, *, side: str, pending: bool) -> None:
    save_preview(
        {
            "symbol": "DOGEUSDT",
            "live_setup_id": sid,
            "revision": 1,
            "strategy": {"planned_long_qty": "200", "entry_type": "Limit", "primary_side": side},
            "action_lines": [],
            "readiness": {"variant": "A"},
        },
        root=paths["preview"],
    )
    save_real_session(
        {
            "symbol": "DOGEUSDT",
            "live_setup_id": sid,
            "entry_submit_status": "EXCHANGE_ACCEPTED" if pending else "ORDER_CONFIRMED",
            "entry_order_link_generation": 15,
            "pending_entry_session_active": pending,
            "real_session_active": not pending,
            "primary_side": side,
            "trigger_price": "0.04790",
            "order_map": {LIVE_ENTRY_REF: {"order_id": "oid-p3", "order_link_id": "h:test:g15"}},
            "confirmed_position_snapshot": {
                "symbol": "DOGEUSDT",
                "long_qty": "100",
                "short_qty": "50",
            },
        },
        root=paths["real_exec"],
    )


def _install_phases(
    env,
    sid: str,
    arrival: str,
    writes: list[str],
    seen: dict[str, Any],
    followup: str | None = None,
) -> None:
    monkeypatch = env["monkeypatch"]
    arm = threading.Event()
    seen["arm"] = arm
    seen["armed_once"] = False
    seen["follow"] = threading.Event()
    root = env["paths"]["real_exec"]

    def _note_follow(phase: str) -> None:
        if followup == phase and not seen.get("follow_set"):
            seen["follow_set"] = True
            seen["follow"].set()

    def _maybe_arm(phase: str) -> None:
        _note_follow(phase)
        if arrival != phase or seen["armed_once"]:
            return
        seen["armed_once"] = True
        arm.set()
        deadline = time.monotonic() + 5
        while not personal_amend_pending("DOGEUSDT", sid):
            if time.monotonic() > deadline:
                raise AssertionError("amend did not register during " + phase)
            time.sleep(0.002)

    def _flat(**kwargs: Any) -> dict[str, Any]:
        seen["phases"].append("flat")
        _maybe_arm("flat")
        time.sleep(_ms("flat_snapshot"))
        return {"ok": True, "released": False, "actual_exchange_writes": 0}

    def _pending(**kwargs: Any) -> dict[str, Any]:
        seen["phases"].append("pending")
        _maybe_arm("pending")
        time.sleep(0.03)
        return {"ok": True, "actual_exchange_writes": 0, "promoted_to_real_session": False}

    def _positions(self: Any, *, symbol: str) -> dict[str, Any]:
        n = seen["position_reads"]
        seen["position_reads"] += 1
        if n == 0:
            seen["phases"].append("positions")
            _maybe_arm("positions")
            time.sleep(_ms("position_confirmation"))
            seen["inflight_price"] = (load_real_session("DOGEUSDT", sid, root=root) or {}).get("trigger_price")
        else:
            seen["phases"].append("positions_refetch")
            seen["refetch_price"] = (load_real_session("DOGEUSDT", sid, root=root) or {}).get("trigger_price")
        if n > 0 and seen.get("flat_refetch"):
            return {"ok": True, "symbol": symbol, "actual_exchange_writes": 0, "mocked": True, "positions": [], "flat": True}
        return {
            "ok": True,
            "symbol": symbol,
            "actual_exchange_writes": 0,
            "mocked": True,
            "positions": [
                {"symbol": symbol, "positionIdx": 1, "side": "Buy", "size": "100"},
                {"symbol": symbol, "positionIdx": 2, "side": "Sell", "size": "50"},
            ],
        }

    def _orders(symbol: str, executor: Any = None, **kwargs: Any) -> Any:
        seen["order_reads"] = int(seen.get("order_reads") or 0) + 1
        seen["phases"].append("open_orders")
        _maybe_arm("open_orders")
        time.sleep(_ms("open_order_fetch") if seen["order_reads"] == 1 else _ms("one_order_realtime"))
        from research_charts.hlm_hedge_worker_snapshot_v1 import WorkerOpenOrdersSnapshot

        return WorkerOpenOrdersSnapshot(ok=True, orders=(), source="p3-audit")

    def _prefetch_flat(*args: Any, **kwargs: Any) -> dict[str, Any]:
        return {
            "ok": True,
            "long_qty": 0.0,
            "short_qty": 0.0,
            "open_orders_total": 0,
            "entry_open_matches": 0,
            "positions_ok": True,
            "open_orders_ok": True,
        }

    monkeypatch.setattr(
        "research_charts.hlm_live_flat_position_reconcile_v1.reconcile_flat_position_lifecycle_session",
        _flat,
    )
    monkeypatch.setattr(
        "hlm.reconciliation.flat_position_lifecycle.reconcile_flat_position_lifecycle_session",
        _flat,
    )
    monkeypatch.setattr(
        "research_charts.hlm_autonomous_worker_v1.reconcile_flat_position_lifecycle_session",
        _flat,
    )
    monkeypatch.setattr(
        "hlm.reconciliation.flat_position_lifecycle.prefetch_exchange_snapshot",
        _prefetch_flat,
    )
    monkeypatch.setattr(
        "hlm.reconciliation.flat_position_lifecycle.build_flat_reconcile_snapshot",
        lambda **kw: _prefetch_flat(),
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_pending_entry_v1.reconcile_pending_entry_session",
        _pending,
    )
    import research_charts.hlm_live_real_execution_v1 as execution

    monkeypatch.setattr(execution.HlmLiveRealExecutor, "reconcile_positions", _positions)
    monkeypatch.setattr("research_charts.hlm_hedge_worker_snapshot_v1.fetch_worker_open_orders", _orders)
    monkeypatch.setattr(
        "research_charts.hlm_live_flat_position_reconcile_v1.maybe_flat_reconcile_at_worker_tick",
        lambda **kw: None,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_real_worker_bridge_v1._start_ws_listener_if_needed",
        lambda: None,
    )

    class _Acct:
        long_qty = Decimal("100")
        short_qty = Decimal("50")
        long_avg = Decimal("0.04700")
        short_avg = Decimal("0.04800")
        realized_gross_pnl = Decimal("0")
        fees_paid = Decimal("0")
        funding_net = Decimal("0")
        ledger_revision = "p3-audit"
        accounting_status = "ok"
        net_qty = Decimal("50")

        def to_dict(self) -> dict[str, str]:
            return {"long_qty": "100", "short_qty": "50", "accounting_status": "ok"}

        def __getattr__(self, name: str) -> Any:
            if name.endswith("qty") or name.endswith("price") or name.endswith("pnl"):
                return Decimal("0")
            return None

    class _Setup:
        accounting = _Acct()
        fills: list[Any] = []
        recorded_trade_generation = 15

        def has_startup_authority(self, trade_generation: int | None = None) -> bool:
            return True

        def __getattr__(self, name: str) -> Any:
            return None

    class _Engine:
        def ensure_setup(self, *a: Any, **k: Any) -> _Setup:
            return _Setup()

        def _position_snapshot(self, st: Any) -> Any:
            class _Snap:
                mark_price = Decimal("0.04750")
                long_qty = Decimal("100")
                short_qty = Decimal("50")

            return _Snap()

        def ingest_ws_message(self, msg: Any) -> list[Any]:
            return []

    monkeypatch.setattr("research_charts.hlm_live_real_worker_bridge_v1.get_engine", lambda **kw: _Engine())

    def _stamp(name: str) -> None:
        origin = seen.get("origin")
        if origin is None:
            return
        seen.setdefault("marks", {})
        if name not in seen["marks"]:
            seen["marks"][name] = round((time.monotonic() - origin) * 1000.0, 2)

    def _p1hfg(**kwargs: Any) -> dict[str, Any]:
        _stamp("p1hfg_write")
        seen["phases"].append("p1hfg_write")
        acct = kwargs.get("accounting")
        seen["protective_long_qty"] = str(getattr(acct, "long_qty", ""))
        seen["protective_source"] = getattr(acct, "data_source", None)
        seen["fresh_fn"] = kwargs.get("fresh_positions_fn")
        seen["protective_session"] = kwargs.get("session_doc")
        _maybe_arm("exchange_write")
        time.sleep(_ms("four_exchange_writes") / 4)
        writes.append("conditional_create")
        writes.append("partial_short_tp")
        _maybe_arm("write_confirm")
        time.sleep(_ms("four_exchange_writes") / 4)
        return {"ok": True, "actual_exchange_writes": 2, "reason": ""}

    def _be_auth(**kwargs: Any) -> dict[str, Any]:
        return {"authorized": True, "reason": None, "gate": {}}

    def _plan(**kwargs: Any) -> dict[str, Any]:
        return {"ok": True, "accounting": kwargs.get("ledger"), "exit_levels": {}, "sync_plan": {"legs": {}}}

    def _sync(**kwargs: Any) -> dict[str, Any]:
        _stamp("dynamic_be")
        seen["phases"].append("dynamic_be")
        _maybe_arm("dynamic_be")
        time.sleep(_ms("four_exchange_writes") / 4)
        writes.append("full_long_tp")
        time.sleep(_ms("four_exchange_writes") / 4)
        writes.append("full_short_sl")
        seen["be_suppressed"] = note_periodic_yield_boundary("inside_dynamic_be_legs") is None
        return {"ok": True, "actual_exchange_writes": 2, "skipped": False}

    monkeypatch.setattr("research_charts.hlm_hedge_execution_v1.process_p1hfg_tick", _p1hfg)
    monkeypatch.setattr(
        "research_charts.hlm_live_real_dynamic_be_authorization_v1.dynamic_be_exit_worker_writes_authorized",
        _be_auth,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_real_exit_lifecycle_v1.plan_real_dynamic_exit_sync",
        _plan,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_real_exit_sync_v1.sync_dynamic_exits_to_real_exchange",
        _sync,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_real_worker_bridge_v1.sync_dynamic_exits_to_real_exchange",
        _sync,
    )
    monkeypatch.setattr("research_charts.workspace_session.get_workspace", lambda: None)

    def _fault(**kwargs: Any) -> None:
        extra = kwargs.get("extra") if isinstance(kwargs.get("extra"), dict) else {}
        seen.setdefault("faults", []).append(
            {
                "stage": kwargs.get("stage"),
                "error_type": kwargs.get("error_type"),
                "message": str(kwargs.get("message") or "")[:300],
                "traceback": str(extra.get("traceback") or "")[:1200],
            }
        )

    monkeypatch.setattr("research_charts.hlm_worker_execution_fault_v1.record_worker_execution_fault", _fault)
    monkeypatch.setattr(
        "research_charts.hlm_worker_execution_fault_v1.clear_worker_execution_fault",
        lambda **kwargs: None,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_full_trade_closure_v1.process_full_trade_be_closure_tick",
        lambda **kwargs: {"ok": True, "skipped": True, "actual_exchange_writes": 0},
    )
    import research_charts.hlm_autonomous_worker_v1 as worker_mod

    real_load = worker_mod.load_real_session

    def _load(*args: Any, **kwargs: Any):
        doc = real_load(*args, **kwargs)
        _maybe_arm("at_acquire")
        return doc

    monkeypatch.setattr(worker_mod, "load_real_session", _load)

    def _ready(**kwargs: Any) -> dict[str, Any]:
        _maybe_arm("near_completion")
        time.sleep(0.03)
        return {"hedge_execution_would_run": False}

    monkeypatch.setattr(worker_mod, "compute_hedge_readiness_observe", _ready)
    monkeypatch.setattr(
        "research_charts.hlm_hedge_execution_gate_v1.hedge_execution_writes_allowed",
        lambda: True,
    )
    monkeypatch.setattr(
        "research_charts.hlm_hedge_worker_snapshot_v1.should_run_p1hfg_worker_tick",
        lambda **kw: (True, "p3_audit"),
    )
    monkeypatch.setattr(
        "research_charts.hlm_central_post_fill_reconcile_v1.reconcile_after_worker_fills",
        lambda **kw: {"ok": True, "confirmed": False},
    )
    monkeypatch.setattr(
        "research_charts.hlm_central_post_fill_reconcile_v1.accounting_for_order_functions",
        lambda session_doc, ledger: ledger,
    )
    monkeypatch.setattr(
        "research_charts.hlm_central_post_fill_reconcile_v1.dependent_position_writes_blocked",
        lambda session_doc: False,
    )


def _amend(sid: str, kind: str, box: dict[str, Any]) -> None:
    t0 = time.monotonic()
    try:
        with personal_amend_lock("DOGEUSDT", sid, kind=kind) as req:
            box["acquired"] = bool(req.acquired)
            box["kind"] = req.kind
            box["wait_ms"] = round((time.monotonic() - t0) * 1000.0, 2)
            doc = load_real_session("DOGEUSDT", sid, root=box["root"]) or {}
            mutate = box.get("mutate")
            if mutate is not None:
                mutate(doc)
            else:
                doc["trigger_price"] = "0.04810"
            save_real_session(doc, root=box["root"])
            time.sleep(0.02)
            box["transport_ms"] = 20.0
    except Exception as exc:
        box["error"] = type(exc).__name__ + ": " + str(exc)
    finally:
        box["total_ms"] = round((time.monotonic() - t0) * 1000.0, 2)
        box["done"].set()


def _run(env, sid: str, *, pending: bool, side: str, arrival: str, session_patch=None, after_install=None, mutate=None) -> dict[str, Any]:
    env["boundaries"].clear()
    env["yielded"].clear()
    _save(env["paths"], sid, side=side, pending=pending)
    if session_patch is not None:
        session_patch()
    writes: list[str] = []
    seen: dict[str, Any] = {"phases": [], "position_reads": 0, "marks": {}}
    _install_phases(env, sid, arrival, writes, seen)
    if after_install is not None:
        after_install(seen)
    kind = "entry_limit" if side == "long" else "hedge_native_trigger"
    box: dict[str, Any] = {"done": threading.Event(), "root": env["paths"]["real_exec"], "mutate": mutate}
    from research_charts.hlm_autonomous_worker_v1 import reconcile_owned_session

    holder: dict[str, Any] = {}

    def _worker() -> None:
        t0 = time.monotonic()
        seen["origin"] = t0
        try:
            holder["out"] = reconcile_owned_session("DOGEUSDT", sid, exec_root=env["paths"]["real_exec"])
        except Exception as exc:
            holder["error"] = type(exc).__name__ + ": " + str(exc)
        holder["worker_ms"] = round((time.monotonic() - t0) * 1000.0, 2)

    worker = threading.Thread(target=_worker, daemon=True)
    worker.start()
    if arrival != "none":
        assert seen["arm"].wait(timeout=5)
        threading.Thread(target=_amend, args=(sid, kind, box), daemon=True).start()
        assert box["done"].wait(timeout=8)
    worker.join(timeout=8)
    out = holder.get("out") or {}
    tick = out.get("worker_tick") if isinstance(out.get("worker_tick"), dict) else {}
    tick_error = out.get("worker_tick_error") if isinstance(out.get("worker_tick_error"), dict) else {}
    meta = out.get("cooperative_yield") or tick.get("cooperative_yield") or tick_error.get("cooperative_yield") or {}
    return {
        "arrival": arrival,
        "side": side,
        "wait_ms": box.get("wait_ms"),
        "total_ms": box.get("total_ms"),
        "boundary": meta.get("boundary"),
        "worker_ms": holder.get("worker_ms"),
        "position_reads": seen["position_reads"],
        "writes": list(writes),
        "phases": list(seen["phases"]),
        "boundaries_seen": list(env["boundaries"]),
        "yielded_boundaries": list(env["yielded"]),
        "inflight_price": seen.get("inflight_price"),
        "refetch_price": seen.get("refetch_price"),
        "final_price": (load_real_session("DOGEUSDT", sid, root=env["paths"]["real_exec"]) or {}).get("trigger_price"),
        "be_suppressed": seen.get("be_suppressed"),
        "error": box.get("error") or holder.get("error"),
        "tick_fault": tick.get("execution_fault") or tick_error.get("execution_fault") or tick.get("message") or tick_error.get("message"),
        "faults": list(seen.get("faults") or []),
        "yield_recovery": out.get("yield_recovery") or tick.get("yield_recovery"),
        "marks": dict(seen.get("marks") or {}),
        "protective_long_qty": seen.get("protective_long_qty"),
        "protective_source": seen.get("protective_source"),
        "fresh_fn": seen.get("fresh_fn"),
        "protective_session": seen.get("protective_session"),
        "order_reads": seen.get("order_reads"),
    }


@pytest.mark.parametrize("side", ["long", "short"])
@pytest.mark.parametrize(
    "arrival,expected",
    [
        ("at_acquire", "before_pending_entry"),
        ("flat", "after_flat_reconcile"),
        ("positions", "after_position_confirmation"),
        ("open_orders", "before_p1hfg"),
        ("exchange_write", "before_deferred_activation"),
        ("write_confirm", "before_deferred_activation"),
        ("dynamic_be", "before_full_trade_closure"),
        ("near_completion", None),
    ],
)
def test_arrival_uses_next_unused_boundary(env, side, arrival, expected):
    row = _run(env, "hlm-p3-" + side + "-" + arrival, pending=False, side=side, arrival=arrival)
    assert row["error"] is None, row
    assert row["tick_fault"] in (None, ""), row
    if expected is None:
        assert row["yielded_boundaries"] == [], row
        assert row["wait_ms"] < 100
    else:
        assert row["yielded_boundaries"] == [expected], row
    assert row["final_price"] == "0.04810"
    if arrival == "positions":
        assert row["inflight_price"] == "0.04790"
        assert row["refetch_price"] == "0.04810"
        assert row["position_reads"] >= 2
    if arrival == "dynamic_be":
        assert row["be_suppressed"] is True
        assert row["writes"] == ["conditional_create", "partial_short_tp", "full_long_tp", "full_short_sl"]
    if arrival == "at_acquire":
        assert row["wait_ms"] < 80
        assert row["worker_ms"] > row["wait_ms"] + 20


def test_pending_session_yields_after_pending_not_before(env):
    row = _run(env, "hlm-p3-pending", pending=True, side="long", arrival="pending")
    assert row["error"] is None, row
    assert row["boundary"] == "after_pending_entry", row
    assert row["final_price"] == "0.04810"


def test_second_amend_waits_after_the_single_yield(env):
    sid = "hlm-p3-second"
    _save(env["paths"], sid, side="short", pending=False)
    writes: list[str] = []
    seen: dict[str, Any] = {"phases": [], "position_reads": 0}
    _install_phases(env, sid, "at_acquire", writes, seen, followup="dynamic_be")
    first: dict[str, Any] = {"done": threading.Event(), "root": env["paths"]["real_exec"]}
    second: dict[str, Any] = {"done": threading.Event(), "root": env["paths"]["real_exec"]}
    from research_charts.hlm_autonomous_worker_v1 import reconcile_owned_session

    holder: dict[str, Any] = {}

    def _worker() -> None:
        holder["out"] = reconcile_owned_session("DOGEUSDT", sid, exec_root=env["paths"]["real_exec"])

    worker = threading.Thread(target=_worker, daemon=True)
    worker.start()
    assert seen["arm"].wait(timeout=5), "worker did not reach the first lock-held load"
    threading.Thread(target=_amend, args=(sid, "hedge_native_trigger", first), daemon=True).start()
    assert first["done"].wait(timeout=8)
    assert seen["follow"].wait(timeout=5)
    threading.Thread(target=_amend, args=(sid, "close_rest_native_trigger", second), daemon=True).start()
    assert second["done"].wait(timeout=8)
    worker.join(timeout=8)
    meta = holder["out"].get("cooperative_yield") or {}
    assert meta.get("boundary") == "before_pending_entry"
    assert second["wait_ms"] > first["wait_ms"]
    assert writes == ["conditional_create", "partial_short_tp", "full_long_tp", "full_short_sl"]


def test_cross_setup_yield_does_not_release_the_other_lock(env):
    _save(env["paths"], "hlm-p3-setup-a", side="long", pending=False)
    _save(env["paths"], "hlm-p3-setup-b", side="short", pending=False)
    held = threading.Event()
    release = threading.Event()

    def _hold() -> None:
        with personal_amend_lock("DOGEUSDT", "hlm-p3-setup-b", kind="hedge_native_trigger") as req:
            assert req.acquired
            held.set()
            assert release.wait(timeout=5)

    threading.Thread(target=_hold, daemon=True).start()
    assert held.wait(timeout=2)
    writes: list[str] = []
    seen: dict[str, Any] = {"phases": [], "position_reads": 0}
    _install_phases(env, "hlm-p3-setup-a", "at_acquire", writes, seen)
    box: dict[str, Any] = {"done": threading.Event(), "root": env["paths"]["real_exec"]}
    from research_charts.hlm_autonomous_worker_v1 import reconcile_owned_session

    holder: dict[str, Any] = {}

    def _worker() -> None:
        holder["out"] = reconcile_owned_session("DOGEUSDT", "hlm-p3-setup-a", exec_root=env["paths"]["real_exec"])

    worker = threading.Thread(target=_worker, daemon=True)
    worker.start()
    assert seen["arm"].wait(timeout=5)
    threading.Thread(target=_amend, args=("hlm-p3-setup-a", "entry_limit", box), daemon=True).start()
    assert box["done"].wait(timeout=5)
    worker.join(timeout=8)
    out = holder["out"]
    assert (out.get("cooperative_yield") or {}).get("boundary") == "before_pending_entry"
    assert personal_amend_pending("DOGEUSDT", "hlm-p3-setup-b")
    release.set()


def test_production_checkpoint_order_is_the_source_order():
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    worker_text = (root / "hlm_autonomous_worker_v1.py").read_text()
    bridge_text = (root / "hlm_live_real_worker_bridge_v1.py").read_text()
    worker_names = [
        "before_pending_entry",
        "after_pending_entry",
        "after_flat_reconcile",
        "after_position_confirmation",
    ]
    bridge_names = [
        '_yield_tick("before_p1hfg")',
        'protected_exchange_section("p1hfg_tick")',
        '_yield_tick("before_deferred_activation")',
        '_yield_tick("before_initial_tp")',
        '_yield_tick("before_dynamic_be")',
        'protected_exchange_section("dynamic_be_legs")',
        '_yield_tick("before_full_trade_closure")',
        '_yield_tick("before_initial_tp_completion")',
    ]
    worker_calls = [f'_reconcile_yield_boundary(\n                        "{name}"' for name in worker_names]
    assert [worker_text.index(n) for n in worker_calls] == sorted(worker_text.index(n) for n in worker_calls)
    assert [bridge_text.index(n) for n in bridge_names] == sorted(bridge_text.index(n) for n in bridge_names)
    tick_start = bridge_text.index("def _yield_tick")
    tick_end = bridge_text.index("from .hlm_live_gate_v1 import mock_execution_enabled", tick_start)
    tick_body = bridge_text[tick_start:tick_end]
    assert "adopt_post_yield_position_read" in tick_body
    assert "position_refresh" in tick_body


def test_stale_position_probe_survives_the_yield(env):
    """A flat read during the gap must replace the hedge probe captured before the yield."""
    from research_charts.hlm_hedge_cancel_position_confirm_v1 import resolve_long_position_for_hedge_tick
    from research_charts.hlm_live_real_store_v1 import load_real_session, save_real_session
    from research_charts.hlm_setup_ledger_v1 import HlmAccountingState
    import research_charts.hlm_central_post_fill_reconcile_v1 as post

    real_accounting = post.accounting_for_order_functions
    sid = "hlm-p3-stale-probe"
    root = env["paths"]["real_exec"]

    def _patch() -> None:
        doc = load_real_session("DOGEUSDT", sid, root=root) or {}
        doc["confirmed_position_snapshot"] = {
            "status": "confirmed",
            "symbol": "DOGEUSDT",
            "live_setup_id": sid,
            "long_qty": "100",
            "short_qty": "50",
            "ledger_revision": "p3-audit",
        }
        save_real_session(doc, root=root)

    def _after(seen: dict[str, Any]) -> None:
        seen["flat_refetch"] = True
        env["monkeypatch"].setattr(post, "accounting_for_order_functions", real_accounting)
        ledger = HlmAccountingState(
            hedge_setup_id=sid.replace("-live", ""),
            symbol="DOGEUSDT",
            original_main_position_qty=Decimal("100"),
            long_qty=Decimal("100"),
            long_avg=Decimal("0.04700"),
            short_qty=Decimal("50"),
            short_avg=Decimal("0.04800"),
            realized_gross_pnl=Decimal("0"),
            fees_paid=Decimal("0"),
            funding_net=Decimal("0"),
            fill_count=1,
            ledger_revision="p3-audit",
            data_source="engine",
            accounting_status="ok",
        )

        class _Setup:
            accounting = ledger
            fills: list[Any] = []
            recorded_trade_generation = 15

            def has_startup_authority(self, trade_generation: int | None = None) -> bool:
                return True

            def __getattr__(self, name: str) -> Any:
                return None

        class _Engine:
            def ensure_setup(self, *a: Any, **k: Any) -> _Setup:
                return _Setup()

            def _position_snapshot(self, st: Any) -> Any:
                class _Snap:
                    mark_price = Decimal("0.04750")
                    long_qty = Decimal("100")
                    short_qty = Decimal("50")

                return _Snap()

            def ingest_ws_message(self, msg: Any) -> list[Any]:
                return []

        env["monkeypatch"].setattr(
            "research_charts.hlm_live_real_worker_bridge_v1.get_engine",
            lambda **kw: _Engine(),
        )

    def _mutate(doc: dict[str, Any]) -> None:
        doc["trigger_price"] = "0.04810"
        snap = dict(doc.get("confirmed_position_snapshot") or {})
        snap["long_qty"] = "0"
        snap["short_qty"] = "0"
        snap["status"] = "confirmed"
        doc["confirmed_position_snapshot"] = snap

    row = _run(
        env,
        sid,
        pending=False,
        side="long",
        arrival="open_orders",
        session_patch=_patch,
        after_install=_after,
        mutate=_mutate,
    )
    assert row["error"] is None, row
    assert row["tick_fault"] in (None, ""), row
    assert row["yielded_boundaries"] == ["before_p1hfg"], row
    assert row["protective_source"] == "CONFIRMED_POSITION_SNAPSHOT"
    assert Decimal(row["protective_long_qty"]) == Decimal("0")
    fresh = row["fresh_fn"]
    assert callable(fresh)
    probed = fresh(symbol="DOGEUSDT")
    assert Decimal(str(probed["long_qty"])) == Decimal("0")
    decision = resolve_long_position_for_hedge_tick(
        symbol="DOGEUSDT",
        session_doc=row["protective_session"],
        preview=None,
        accounting_long=Decimal(row["protective_long_qty"]),
        accounting_short=Decimal("0"),
        fresh_positions_fn=fresh,
        executor=None,
    )
    assert decision["state"] != "CONFIRMED_LONG_ACTIVE"
    assert decision["long_qty"] == Decimal("0")


def test_protective_write_delay_is_one_handoff(env):
    base = _run(env, "hlm-p3-delay-base", pending=False, side="long", arrival="none")
    early = _run(env, "hlm-p3-delay-early", pending=False, side="long", arrival="at_acquire")
    during_orders = _run(env, "hlm-p3-delay-orders", pending=False, side="long", arrival="open_orders")
    during_be = _run(env, "hlm-p3-delay-be", pending=False, side="short", arrival="dynamic_be")
    assert base["tick_fault"] in (None, ""), base
    assert early["tick_fault"] in (None, ""), early
    early_delay = round(early["marks"]["p1hfg_write"] - base["marks"]["p1hfg_write"], 2)
    order_delay = round(during_orders["marks"]["p1hfg_write"] - base["marks"]["p1hfg_write"], 2)
    assert early_delay < 80
    assert order_delay < base["worker_ms"]
    assert during_be["writes"] == ["conditional_create", "partial_short_tp", "full_long_tp", "full_short_sl"]
    be_at = max(i for i, name in enumerate(during_be["phases"]) if name == "dynamic_be")
    assert any(i > be_at and name == "positions_refetch" for i, name in enumerate(during_be["phases"]))
    assert early["order_reads"] == base["order_reads"]
    assert during_orders["order_reads"] == base["order_reads"] + 1
