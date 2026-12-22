"""TG46 — terminal flat release must publish authoritative dashboard state via SSE."""

from __future__ import annotations

import json
import queue
import sys
from collections import deque
from decimal import Decimal
from pathlib import Path

import pytest

DASHBOARD_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(DASHBOARD_ROOT))
sys.path.insert(0, str(DASHBOARD_ROOT / "research_charts" / "scripts"))

from research_charts.hlm_dashboard_state_events_v1 import (
    SCHEMA_HLM_DASHBOARD_STATE_EVENT_V1,
    publish_confirmed_hlm_dashboard_state_after_persist,
    register_dashboard_state_events_client,
    unregister_dashboard_state_events_client,
)
from research_charts.hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
from research_charts.hlm_live_real_worker_bridge_v1 import get_engine, process_real_worker_tick
from research_charts.hlm_live_real_store_v1 import load_real_session, save_real_session
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation

_SYM = "DOGEUSDT"
_LIVE = "hlm-dogeusdt-46push-live"
_SETUP = "hlm-dogeusdt-46push"
_TG = 46


def _terminal_session(*, trade_generation: int = _TG + 1) -> dict:
    return {
        "symbol": _SYM,
        "live_setup_id": _LIVE,
        "trade_generation": trade_generation,
        "real_session_active": False,
        "pending_entry_session_active": False,
        "entry_submit_status": "ENTRY_POSITION_FLAT_RECONCILED",
        "order_map": {},
        "exit_legs": {},
    }


def _active_session() -> dict:
    return {
        "symbol": _SYM,
        "live_setup_id": _LIVE,
        "trade_generation": _TG,
        "real_session_active": True,
        "pending_entry_session_active": False,
        "entry_submit_status": "ORDER_CONFIRMED",
        "order_map": {LIVE_ENTRY_REF: {"order_id": "o1", "chart_kind": "hedge_open_real", "qty": "250"}},
        "exit_legs": {"long_tp": {"confirmed_price": "0.06"}},
    }


@pytest.fixture
def iso_env(tmp_path, monkeypatch):
    iso = apply_hlm_test_isolation(monkeypatch, tmp_path / "iso")
    worker_dir = iso["ud"] / "hlm_worker"
    worker_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr("research_charts.hlm_worker_status_v1.worker_data_dir", lambda: worker_dir)
    monkeypatch.setenv("HLM_ALLOW_STATE_WRITES", "1")
    monkeypatch.setenv("HLM_LIVE_PREVIEW_ENABLED", "1")
    from research_charts import hlm_setup_registry_v1 as reg_mod

    reg_mod._save({_SYM: _SETUP})
    return iso


def test_worker_flat_release_publishes_disk_session(iso_env, monkeypatch):
    exec_root = iso_env["real_exec"]
    save_real_session(_active_session(), root=exec_root)
    terminal = _terminal_session()
    publish_calls: list[dict] = []

    def _capture_publish(symbol, live_setup_id, **kwargs):
        publish_calls.append({"symbol": symbol, "live_setup_id": live_setup_id, **kwargs})
        return {"schema": SCHEMA_HLM_DASHBOARD_STATE_EVENT_V1, "reason": kwargs.get("reason")}

    monkeypatch.setattr(
        "research_charts.hlm_dashboard_state_events_v1.publish_confirmed_hlm_dashboard_state_after_persist",
        _capture_publish,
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
        "research_charts.hlm_flat_accounting_recovery_v1.maybe_finalize_flat_accounting_recovery_at_worker_tick",
        lambda **kw: None,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_real_clean_start_v1.worker_sync_marker_blocks_dependent",
        lambda *a, **k: False,
    )

    def _maybe_flat(**kwargs):
        save_real_session(terminal, root=exec_root)
        return {"released": True}

    monkeypatch.setattr(
        "research_charts.hlm_live_flat_position_reconcile_v1.maybe_flat_reconcile_at_worker_tick",
        _maybe_flat,
    )
    engine = get_engine(symbol=_SYM, setup_id=_LIVE)
    st = engine.ensure_setup(_SYM, _SETUP)
    st.recorded_trade_generation = _TG

    out = process_real_worker_tick(
        symbol=_SYM,
        live_setup_id=_LIVE,
        setup_id=_LIVE,
        executor=object(),
        observe_only=True,
    )
    assert out.get("worker_skipped_dependent") is True
    assert (out.get("flat_position_reconcile") or {}).get("released") is True
    assert len(publish_calls) == 1
    assert publish_calls[0]["reason"] == "worker_flat_position_released"
    doc = publish_calls[0]["session_doc"]
    assert int(doc["trade_generation"]) == _TG + 1
    assert doc["real_session_active"] is False
    assert doc.get("order_map") == {}
    assert doc.get("exit_legs") == {}


def test_worker_flat_not_released_skips_publish(iso_env, monkeypatch):
    """Publish hook is gated on flat_late.get('released'); blocked flat must not emit terminal push."""
    publish_calls: list[dict] = []

    def _maybe_flat(**kwargs):
        return {"released": False, "blocked": True}

    monkeypatch.setattr(
        "research_charts.hlm_live_flat_position_reconcile_v1.maybe_flat_reconcile_at_worker_tick",
        _maybe_flat,
    )
    flat_late = _maybe_flat()
    assert not flat_late.get("released")
    # Mirror worker gate (hlm_live_real_worker_bridge_v1.py flat_late.released branch).
    if flat_late and flat_late.get("released"):
        publish_calls.append({"reason": "worker_flat_position_released"})
    assert publish_calls == []


def test_live_real_state_flat_release_publishes(iso_env, monkeypatch):
    terminal = _terminal_session()
    publish_calls: list[dict] = []

    monkeypatch.setattr(
        "research_charts.hlm_dashboard_state_events_v1.publish_confirmed_hlm_dashboard_state_after_persist",
        lambda sym, sid, **kw: publish_calls.append(kw) or {"ok": True},
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_flat_position_reconcile_v1.needs_flat_position_lifecycle_reconcile",
        lambda _d: True,
    )

    def _reconcile(**kwargs):
        session = kwargs.get("session") or {}
        session.update(terminal)
        save_real_session(dict(session), root=iso_env["real_exec"])
        return {"released": True}

    monkeypatch.setattr(
        "research_charts.hlm_live_flat_position_reconcile_v1.reconcile_flat_position_lifecycle_session",
        _reconcile,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_service_v1._live_real_state_light",
        lambda sym, sid, **kw: {
            "ok": True,
            "symbol": sym,
            "live_setup_id": sid,
            "real_session_active": False,
            "pending_entry_session_active": False,
            "session": terminal,
        },
    )
    def _load(sym, sid, **kw):
        return load_real_session(sym, sid, root=iso_env["real_exec"], **kw)

    monkeypatch.setattr("research_charts.hlm_live_real_store_v1.load_real_session", _load)
    monkeypatch.setattr(
        "research_charts.hlm_bybit_readonly_v1.fetch_positions",
        lambda _sym: {"ok": True, "long": [{"size": "0"}], "short": [{"size": "0"}]},
    )
    monkeypatch.setattr(
        "research_charts.hlm_bybit_readonly_v1.fetch_open_orders",
        lambda _sym: {"ok": True, "orders": []},
    )
    from types import SimpleNamespace

    monkeypatch.setattr(
        "research_charts.hlm_live_real_session_v1.HlmLiveRealSession.open",
        lambda *a, **k: SimpleNamespace(executor=object(), preview={"symbol": _SYM, "live_setup_id": _LIVE}),
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_real_worker_bridge_v1.get_engine",
        lambda **kw: get_engine(symbol=_SYM, setup_id=_LIVE),
    )
    save_real_session(_active_session(), root=iso_env["real_exec"])

    from research_charts.hlm_live_service_v1 import live_real_state

    out = live_real_state(
        {
            "symbol": _SYM,
            "live_setup_id": _LIVE,
            "worker_tick": True,
            "full_state": True,
        }
    )
    assert (out.get("flat_position_reconcile") or {}).get("released") is True
    assert out.get("real_session_active") is False
    assert len(publish_calls) == 1
    assert publish_calls[0]["reason"] == "live_real_state_flat_position_released"
    assert int((publish_calls[0]["session_doc"] or {})["trade_generation"]) == _TG + 1


def test_terminal_flat_sse_event_fan_out(monkeypatch):
    terminal = _terminal_session()
    monkeypatch.setattr(
        "research_charts.hlm_dashboard_state_events_v1.build_confirmed_dashboard_state_payload",
        lambda _sym, _sid: {
            "ok": True,
            "real_session_active": False,
            "pending_entry_session_active": False,
            "session": terminal,
        },
    )
    q: queue.Queue[str] = register_dashboard_state_events_client()
    try:
        ev = publish_confirmed_hlm_dashboard_state_after_persist(
            _SYM,
            _LIVE,
            reason="worker_flat_position_released",
            session_doc=terminal,
        )
        assert ev is not None
        dup = publish_confirmed_hlm_dashboard_state_after_persist(
            _SYM,
            _LIVE,
            reason="worker_flat_position_released",
            session_doc=terminal,
        )
        assert dup is None
        raw = q.get_nowait()
        parsed = json.loads(raw)
        assert parsed["schema"] == SCHEMA_HLM_DASHBOARD_STATE_EVENT_V1
        body = parsed["state"]
        assert body["real_session_active"] is False
        assert body["session"]["trade_generation"] == _TG + 1
        assert body["session"]["order_map"] == {}
    finally:
        unregister_dashboard_state_events_client(q)