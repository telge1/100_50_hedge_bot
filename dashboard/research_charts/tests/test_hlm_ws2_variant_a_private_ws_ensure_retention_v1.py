"""WS-2 Variant A — ensure on REAL UI, stale REST sync epoch guard, latch retention."""

from __future__ import annotations

import threading
from typing import Any
from unittest.mock import MagicMock

import pytest

from research_charts.hlm_autonomous_worker_v1 import (
    private_ws_start_requested,
    request_autonomous_private_ws_start,
)
from research_charts.hlm_private_ws_readiness_v1 import (
    mark_exchange_sync_complete,
    patch_readiness,
    readiness_from_status,
)
from research_charts.hlm_private_ws_service_v1 import ensure_private_ws
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation


@pytest.fixture
def ws2a_env(tmp_path, monkeypatch):
    paths = apply_hlm_test_isolation(monkeypatch, tmp_path / "ws2a")
    worker_dir = paths["ud"] / "hlm_worker"
    worker_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr("research_charts.hlm_worker_status_v1.worker_data_dir", lambda: worker_dir)
    monkeypatch.setenv("HLM_PRIVATE_READ_ENABLED", "1")
    monkeypatch.setenv("HLM_ALLOW_STATE_WRITES", "1")
    monkeypatch.setenv("HLM_LIVE_PREVIEW_ENABLED", "1")
    monkeypatch.setenv("HLM_AUTONOMOUS_WORKER_ENABLED", "0")
    monkeypatch.setenv("HLM_AUTONOMOUS_WS_ENABLED", "1")
    yield paths


def test_stale_rest_sync_ignored_when_connection_epoch_advanced(ws2a_env):
    patch_readiness(
        {
            "connection_epoch": 5,
            "connected": True,
            "authenticated": True,
            "exchange_synced": False,
            "overall": "NOT_READY",
        }
    )
    mark_exchange_sync_complete(connection_epoch=4, symbols=["DOGEUSDT"], conflict=False)
    snap = readiness_from_status()
    assert int(snap.get("connection_epoch") or 0) == 5
    assert snap.get("exchange_synced") is False
    assert str(snap.get("last_stale_sync_ignored_at") or "") > ""


def test_fresh_rest_sync_updates_exchange_synced_at_current_epoch(ws2a_env):
    patch_readiness(
        {
            "connection_epoch": 3,
            "connected": True,
            "authenticated": True,
            "position_subscribed": True,
            "order_subscribed": True,
            "heartbeat_ok": True,
            "heartbeat_evidence_epoch": 3,
            "exchange_synced": False,
        }
    )
    mark_exchange_sync_complete(connection_epoch=3, symbols=["DOGEUSDT"])
    snap = readiness_from_status()
    assert snap.get("exchange_synced") is True
    assert int(snap.get("connection_epoch") or 0) == 3


def test_ensure_requests_start_latch_idempotently(ws2a_env, monkeypatch):
    calls: list[str] = []

    def _req(**kw: Any) -> bool:
        calls.append(str(kw.get("reason") or ""))
        return True

    monkeypatch.setattr(
        "research_charts.hlm_private_ws_service_v1.request_private_ws_connection",
        lambda *, reason: _req(reason=reason) or None,
    )
    monkeypatch.setattr(
        "research_charts.hlm_private_ws_service_v1.readiness_public_snapshot",
        lambda: {"private_ws_readiness": {"overall": "READY", "connection_epoch": 1}},
    )

    ensure_private_ws(symbol="DOGEUSDT", wait_timeout_sec=0.1, reason="panel_open")
    ensure_private_ws(symbol="DOGEUSDT", wait_timeout_sec=0.1, reason="real_ui_mode_selected")
    assert calls and calls[0] == "panel_open"
    assert "real_ui_mode_selected" in calls


def test_reset_setup_path_does_not_clear_private_ws_start_latch(ws2a_env, monkeypatch):
    request_autonomous_private_ws_start(reason="panel_open")
    assert private_ws_start_requested() is True

    gate = MagicMock()
    gate.get = lambda k, d=None: {
        "ok": False,
        "blockers": ["preview:not_flat"],
    }.get(k, d)

    monkeypatch.setattr(
        "research_charts.hlm_safe_reset_setup_v1.assess_safe_reset_flat_gate",
        lambda **kw: gate,
    )
    from hlm.core.direction.models import HlmHedgeValidationError

    from research_charts.hlm_safe_reset_setup_v1 import safe_reset_setup

    class _Sess:
        symbol = "DOGEUSDT"
        hedge_setup_id = "hlm-dogeusdt-test"

    with pytest.raises(HlmHedgeValidationError):
        safe_reset_setup(_Sess(), {"confirm": True, "symbol": "DOGEUSDT"})
    assert private_ws_start_requested() is True


def test_direction_and_panel_reasons_keep_start_requested(ws2a_env):
    request_autonomous_private_ws_start(reason="panel_open")
    assert request_autonomous_private_ws_start(reason="direction_short_selected") is True
    assert private_ws_start_requested() is True


def test_concurrent_stale_rest_sync_cannot_set_exchange_synced_on_newer_epoch(ws2a_env):
    """Epoch compare and persistence share the status file lock (no TOCTOU on lagged REST sync)."""

    def _base(epoch: int) -> None:
        patch_readiness(
            {
                "connection_epoch": epoch,
                "connected": True,
                "authenticated": True,
                "position_subscribed": True,
                "order_subscribed": True,
                "heartbeat_ok": True,
                "heartbeat_evidence_epoch": epoch,
                "exchange_synced": False,
            }
        )

    errors: list[str] = []

    for _ in range(80):
        _base(5)
        done = threading.Barrier(2)

        def _bump() -> None:
            done.wait()
            patch_readiness(
                {
                    "connection_epoch": 6,
                    "heartbeat_evidence_epoch": 6,
                    "exchange_synced": False,
                }
            )

        def _stale_sync() -> None:
            done.wait()
            mark_exchange_sync_complete(connection_epoch=5, symbols=["DOGEUSDT"], conflict=False)

        t1 = threading.Thread(target=_bump)
        t2 = threading.Thread(target=_stale_sync)
        t1.start()
        t2.start()
        t1.join(timeout=5)
        t2.join(timeout=5)
        snap = readiness_from_status()
        epoch = int(snap.get("connection_epoch") or 0)
        if epoch >= 6 and snap.get("exchange_synced") is True:
            errors.append(f"epoch={epoch} exchange_synced unexpectedly true after stale sync@5")
    assert not errors