"""Unified-branch cooperative yield compatibility (focused C–E on current candidate)."""

from __future__ import annotations

import threading
import time

import pytest

from research_charts.hlm_live_real_exit_lifecycle_v1 import manual_override_map
from research_charts.hlm_live_real_store_v1 import load_real_session, save_real_session
from research_charts.hlm_setup_cooperative_yield_v1 import (
    cooperative_yield_enabled,
    personal_amend_lock,
    personal_amend_pending,
)
from research_charts.tests.test_hlm_native_amend_latency_p2_yield_v1 import (
    _patch_pending,
    _record,
    _run_worker,
    _save,
    env as p2_env,
)


def test_initial_long_tp_operator_uses_single_personal_amend_lock_only():
    from pathlib import Path

    path = Path(__file__).resolve().parents[1] / "hlm_live_initial_long_tp_operator_amend_v1.py"
    text = path.read_text()
    assert 'personal_amend_lock(sym, sid, kind="initial_long_tp_operator")' in text
    assert "serialized_setup(" not in text
    assert "hlm_live_worker_queue_v1" not in text


def test_native_amend_modules_include_initial_long_tp_operator():
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    text = (root / "hlm_live_initial_long_tp_operator_amend_v1.py").read_text()
    assert 'kind="initial_long_tp_operator"' in text
    assert "personal_amend_lock" in text


def test_scenario_c_initial_long_tp_operator_yield_during_worker(p2_env):
    sym, sid = "DOGEUSDT", "hlm-cy-c-initial-tp"
    old_tp = "0.04790"
    new_tp = "0.04855"
    _save(
        sym,
        sid,
        p2_env["paths"],
        real_session_active=True,
        pending_entry_session_active=True,
        trade_generation=15,
        exit_legs={
            "long_tp": {
                "exchange_confirmed_price": old_tp,
                "confirmation_status": "exchange_confirmed",
            }
        },
    )
    entered = threading.Event()
    seen: dict[str, object] = {}

    def _pending(**kwargs):
        entered.set()
        deadline = time.monotonic() + 5
        while not personal_amend_pending(sym, sid):
            if time.monotonic() > deadline:
                raise AssertionError("amend missing")
            time.sleep(0.005)
        return {"ok": True, "actual_exchange_writes": 0, "promoted_to_real_session": False}

    def _positions(self, *, symbol: str) -> dict:
        doc = load_real_session(sym, sid, root=p2_env["paths"]["real_exec"]) or {}
        leg = (doc.get("exit_legs") or {}).get("long_tp") or {}
        seen["price"] = leg.get("exchange_confirmed_price") or leg.get("confirmed_price")
        seen["stale"] = seen["price"] == old_tp
        return {"ok": True, "symbol": symbol, "actual_exchange_writes": 0, "mocked": True}

    import research_charts.hlm_live_real_execution_v1 as execution

    p2_env["monkeypatch"].setattr(execution.HlmLiveRealExecutor, "reconcile_positions", _positions)
    _patch_pending(p2_env["monkeypatch"], _pending)

    def _personal() -> None:
        with personal_amend_lock(sym, sid, kind="initial_long_tp_operator") as req:
            assert req.acquired
            doc = load_real_session(sym, sid, root=p2_env["paths"]["real_exec"]) or {}
            doc["exit_legs"] = {
                "long_tp": {
                    "exchange_confirmed_price": new_tp,
                    "confirmation_status": "exchange_confirmed",
                }
            }
            doc["manual_exit_overrides"] = {"long_tp": new_tp}
            save_real_session(doc, root=p2_env["paths"]["real_exec"])

    worker = _run_worker(p2_env, sym, sid)
    assert entered.wait(timeout=5)
    threading.Thread(target=_personal, daemon=True).start()
    worker["thread"].join(timeout=5)
    assert seen["price"] == new_tp
    assert seen["stale"] is False
    meta = (worker["out"] or {}).get("cooperative_yield") or {}
    assert meta.get("selected_kind") == "initial_long_tp_operator"
    assert cooperative_yield_enabled() is True
    _record({"scenario": "C", "kind": "initial_long_tp_operator", "confirmed_price": new_tp})


def test_scenario_d_partial_tp_native_yield_during_worker(p2_env):
    sym, sid = "DOGEUSDT", "hlm-cy-d-partial-tp"
    old_tp = "0.04790"
    new_tp = "0.04770"
    _save(sym, sid, p2_env["paths"], partial_tp_trigger=old_tp)
    entered = threading.Event()
    seen: dict[str, object] = {}

    def _pending(**kwargs):
        entered.set()
        deadline = time.monotonic() + 5
        while not personal_amend_pending(sym, sid):
            if time.monotonic() > deadline:
                raise AssertionError("amend missing")
            time.sleep(0.005)
        return {"ok": True, "actual_exchange_writes": 0, "promoted_to_real_session": False}

    def _positions(self, *, symbol: str) -> dict:
        doc = load_real_session(sym, sid, root=p2_env["paths"]["real_exec"]) or {}
        seen["price"] = doc.get("partial_tp_trigger")
        seen["stale"] = doc.get("partial_tp_trigger") == old_tp
        return {"ok": True, "symbol": symbol, "actual_exchange_writes": 0, "mocked": True}

    import research_charts.hlm_live_real_execution_v1 as execution

    p2_env["monkeypatch"].setattr(execution.HlmLiveRealExecutor, "reconcile_positions", _positions)
    _patch_pending(p2_env["monkeypatch"], _pending)

    def _personal() -> None:
        with personal_amend_lock(sym, sid, kind="partial_tp_native_trigger") as req:
            assert req.acquired
            doc = load_real_session(sym, sid, root=p2_env["paths"]["real_exec"]) or {}
            doc["partial_tp_trigger"] = new_tp
            save_real_session(doc, root=p2_env["paths"]["real_exec"])

    worker = _run_worker(p2_env, sym, sid)
    assert entered.wait(timeout=5)
    threading.Thread(target=_personal, daemon=True).start()
    worker["thread"].join(timeout=5)
    assert seen["price"] == new_tp
    assert seen["stale"] is False
    meta = (worker["out"] or {}).get("cooperative_yield") or {}
    assert meta.get("selected_kind") == "partial_tp_native_trigger"
    _record({"scenario": "D", "kind": "partial_tp_native_trigger", "trigger": new_tp})


def test_scenario_e_worker_respects_operator_long_tp_override(p2_env):
    sym, sid = "DOGEUSDT", "hlm-cy-e-override"
    operator_tp = "0.04850"
    _save(
        sym,
        sid,
        p2_env["paths"],
        real_session_active=True,
        pending_entry_session_active=True,
        manual_exit_overrides={"long_tp": operator_tp},
    )
    entered = threading.Event()
    decision: dict[str, object] = {}

    def _pending(**kwargs):
        entered.set()
        deadline = time.monotonic() + 5
        while not personal_amend_pending(sym, sid):
            if time.monotonic() > deadline:
                raise AssertionError("amend missing")
            time.sleep(0.005)
        return {"ok": True, "actual_exchange_writes": 0, "promoted_to_real_session": False}

    def _positions(self, *, symbol: str) -> dict:
        doc = load_real_session(sym, sid, root=p2_env["paths"]["real_exec"]) or {}
        overrides = manual_override_map(doc)
        decision["overrides"] = overrides
        decision["automatic_writes"] = 0 if overrides.get("long_tp") else 1
        return {"ok": True, "symbol": symbol, "actual_exchange_writes": 0, "mocked": True}

    import research_charts.hlm_live_real_execution_v1 as execution

    p2_env["monkeypatch"].setattr(execution.HlmLiveRealExecutor, "reconcile_positions", _positions)
    _patch_pending(p2_env["monkeypatch"], _pending)

    def _personal() -> None:
        with personal_amend_lock(sym, sid, kind="initial_long_tp_operator") as req:
            assert req.acquired
            doc = load_real_session(sym, sid, root=p2_env["paths"]["real_exec"]) or {}
            doc["manual_exit_overrides"] = {"long_tp": operator_tp}
            doc["exit_legs"] = {
                "long_tp": {
                    "exchange_confirmed_price": operator_tp,
                    "confirmation_status": "exchange_confirmed",
                }
            }
            save_real_session(doc, root=p2_env["paths"]["real_exec"])

    worker = _run_worker(p2_env, sym, sid)
    assert entered.wait(timeout=5)
    threading.Thread(target=_personal, daemon=True).start()
    worker["thread"].join(timeout=5)
    assert decision["overrides"].get("long_tp") == operator_tp
    assert decision["automatic_writes"] == 0
    _record({"scenario": "E", "automatic_writes": 0, "operator_tp": operator_tp})