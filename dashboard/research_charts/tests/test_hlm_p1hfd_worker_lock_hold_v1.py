"""P1HF-D deploy preflight — worker setup lock hold vs personal cancel/amend (isolated)."""

from __future__ import annotations

import threading
import time
from decimal import Decimal
from unittest.mock import MagicMock

import pytest

from research_charts.hlm_autonomous_worker_v1 import reconcile_owned_session
from research_charts.hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
from research_charts.hlm_live_real_store_v1 import save_real_session
from research_charts.hlm_live_store_v1 import save_preview
from research_charts.hlm_live_worker_queue_v1 import serialized_setup
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation


@pytest.fixture
def lock_env(tmp_path, monkeypatch):
    paths = apply_hlm_test_isolation(monkeypatch, tmp_path / "iso")
    monkeypatch.setenv("HLM_LIVE_PREVIEW_ENABLED", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setenv("HLM_ALLOW_STATE_WRITES", "1")
    monkeypatch.setenv("HLM_AUTONOMOUS_OBSERVE_ONLY", "1")
    return paths


def _save_preview(sym: str, sid: str, paths: dict) -> None:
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


def _pending_doc(sym: str, sid: str, *, gen: int = 10) -> dict:
    return {
        "symbol": sym,
        "live_setup_id": sid,
        "entry_submit_status": "EXCHANGE_ACCEPTED",
        "entry_order_link_generation": gen,
        "pending_entry_session_active": True,
        "real_session_active": False,
        "order_map": {LIVE_ENTRY_REF: {"order_id": "oid-lock-1", "order_link_id": f"h:test:g{gen}"}},
    }


def test_slow_worker_reconcile_blocks_personal_cancel_wait(lock_env, monkeypatch):
    """Worker holds lock for slow pending reconcile; personal cancel waits then succeeds."""
    sym, sid = "DOGEUSDT", "hlm-dogeusdt-lockhold-live"
    exec_root = lock_env["real_exec"]
    _save_preview(sym, sid, lock_env)
    save_real_session(_pending_doc(sym, sid), root=exec_root)

    import research_charts.hlm_live_pending_entry_v1 as pend

    def _slow_pending(**kwargs):
        time.sleep(0.35)
        return {"ok": True, "actual_exchange_writes": 0, "promoted_to_real_session": False}

    monkeypatch.setattr(pend, "reconcile_pending_entry_session", _slow_pending)

    worker_done = threading.Event()

    def _worker():
        reconcile_owned_session(sym, sid, exec_root=exec_root)
        worker_done.set()

    threading.Thread(target=_worker, daemon=True).start()
    time.sleep(0.05)
    wait_t0 = time.monotonic()
    with serialized_setup(sym, sid, blocking=True):
        wait_ms = (time.monotonic() - wait_t0) * 1000.0
    worker_done.wait(timeout=5)
    assert wait_ms >= 150.0, f"expected cancel/amend-class wait, got {wait_ms:.1f}ms"


def test_worker_defers_when_personal_holds_lock(lock_env):
    sym, sid = "DOGEUSDT", "hlm-dogeusdt-personal-live"
    exec_root = lock_env["real_exec"]
    save_real_session(_pending_doc(sym, sid), root=exec_root)
    personal_holds = threading.Event()

    def _personal():
        with serialized_setup(sym, sid, blocking=True):
            personal_holds.set()
            time.sleep(0.4)

    threading.Thread(target=_personal, daemon=True).start()
    assert personal_holds.wait(timeout=2)
    out = reconcile_owned_session(sym, sid, exec_root=exec_root)
    assert out.get("reconcile_deferred") == "setup_lock_busy"


def test_reconcile_audit_includes_lock_hold_meta(lock_env, monkeypatch):
    sym, sid = "DOGEUSDT", "hlm-dogeusdt-holdmeta-live"
    exec_root = lock_env["real_exec"]
    _save_preview(sym, sid, lock_env)
    save_real_session(_pending_doc(sym, sid, gen=12), root=exec_root)

    import research_charts.hlm_live_pending_entry_v1 as pend

    monkeypatch.setattr(
        pend,
        "reconcile_pending_entry_session",
        lambda **kw: {"ok": True, "actual_exchange_writes": 0},
    )

    import research_charts.hlm_autonomous_worker_v1 as aw

    captured: list[dict] = []

    def _capture_audit(**kwargs):
        captured.append(dict(kwargs.get("payload") or {}))

    monkeypatch.setattr(aw, "append_audit_event", _capture_audit)
    reconcile_owned_session(sym, sid, exec_root=exec_root)
    assert captured
    meta = captured[-1].get("meta") or {}
    assert "setup_lock_hold_ms" in meta
    assert meta.get("rest_calls_inside_setup_lock", 0) >= 1
    assert int(_pending_doc(sym, sid, gen=12)["entry_order_link_generation"]) == 12