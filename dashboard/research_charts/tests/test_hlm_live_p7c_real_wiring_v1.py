"""P7C — REAL worker + chart wiring (no live Bybit)."""

from __future__ import annotations

from research_charts.hlm_live_real_worker_bridge_v1 import ingest_real_worker_messages, process_real_worker_tick
from research_charts.hlm_live_real_store_v1 import save_real_session
from research_charts.tests.test_hlm_worker_realtime_v1 import _fast_msg, _full_msg


def test_real_worker_ingest_chain_gated(tmp_path, monkeypatch):
    monkeypatch.setenv("HLM_DEV_USER_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("HLM_LIVE_REAL_WRITES", raising=False)
    monkeypatch.delenv("HLM_LIVE_USER_REAL_ARMED", raising=False)
    save_real_session(
        {
            "symbol": "DOGEUSDT",
            "live_setup_id": "hlm-doge-live",
            "real_session_active": True,
            "setup_id": "hlm-doge",
        }
    )
    link = "hlm-setup:hlm-doge:hedge-open-50"
    msgs = [_fast_msg("e1", link=link), _full_msg("e1", link=link)]
    ingest_real_worker_messages(msgs, symbol="DOGEUSDT", setup_id="hlm-doge")
    tick = process_real_worker_tick(
        symbol="DOGEUSDT",
        live_setup_id="hlm-doge-live",
        setup_id="hlm-doge",
    )
    assert tick.get("ok")
    assert tick.get("actual_exchange_writes") == 0