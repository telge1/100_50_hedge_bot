"""P1HE-GI — light live/real/state polling + coalesced full reconcile."""

from __future__ import annotations

import threading
import time
from unittest.mock import patch

import pytest

from research_charts.hlm_live_service_v1 import live_real_state


@pytest.fixture
def p1hegi_env(tmp_path, monkeypatch):
    root = tmp_path / "hlm_state"
    monkeypatch.setenv("HLM_LIVE_PREVIEW_ENABLED", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_EXEC_DIR", str(root / "exec"))
    monkeypatch.setenv("HLM_LIVE_PREVIEW_DIR", str(root / "preview"))
    monkeypatch.setenv("HLM_LIVE_REAL_AUDIT_DIR", str(root / "audit"))
    monkeypatch.setenv("HLM_TEST_ISOLATION_ROOT", str(root))
    monkeypatch.setenv("HLM_ALLOW_STATE_WRITES", "1")
    return root


def test_ui_poll_defaults_to_light_without_exchange_fetch(p1hegi_env):
    sym, sid = "DOGEUSDT", "hlm-dogeusdt-test-live"
    with patch("research_charts.hlm_live_service_v1.require_live_preview_enabled"), patch(
        "research_charts.hlm_bybit_readonly_v1.fetch_open_orders"
    ) as fo, patch("research_charts.hlm_bybit_readonly_v1.fetch_positions") as fp:
        out = live_real_state({"symbol": sym, "live_setup_id": sid, "ui_poll": True})
        fo.assert_not_called()
        fp.assert_not_called()
        assert out.get("light") is True
        assert out.get("state_mode") == "light"
        assert out.get("exchange_snapshot_stale") is True


def test_full_state_coalesces_overlapping_calls(p1hegi_env):
    sym, sid = "DOGEUSDT", "hlm-dogeusdt-test-live"
    calls = {"n": 0}
    lock = threading.Lock()

    def slow_positions(symbol: str):
        with lock:
            calls["n"] += 1
        time.sleep(0.35)
        return {"ok": True, "symbol": symbol, "positions": []}

    with patch("research_charts.hlm_live_service_v1.require_live_preview_enabled"), patch(
        "research_charts.hlm_bybit_readonly_v1.fetch_positions", side_effect=slow_positions
    ), patch("research_charts.hlm_bybit_readonly_v1.fetch_open_orders", return_value={"ok": True, "orders": []}), patch(
        "research_charts.hlm_live_real_session_v1.real_session_active", return_value=False
    ), patch(
        "research_charts.hlm_live_real_store_v1.load_real_session", return_value=None
    ):
        results: list[dict] = []

        def run():
            results.append(live_real_state({"symbol": sym, "live_setup_id": sid, "full_state": True, "worker_tick": False}))

        t1 = threading.Thread(target=run)
        t2 = threading.Thread(target=run)
        t1.start()
        time.sleep(0.05)
        t2.start()
        t1.join(timeout=5)
        t2.join(timeout=5)
        assert len(results) == 2
        assert any(r.get("full_state_inflight") for r in results) or calls["n"] == 1