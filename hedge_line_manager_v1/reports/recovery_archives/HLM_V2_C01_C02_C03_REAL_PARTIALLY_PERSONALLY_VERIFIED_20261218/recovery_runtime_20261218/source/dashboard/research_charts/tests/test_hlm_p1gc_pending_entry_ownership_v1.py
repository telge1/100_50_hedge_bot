"""P1G-C — pending Limit entry session vs hedge-ready real_session."""

from __future__ import annotations

from decimal import Decimal
from unittest.mock import MagicMock

import pytest

from research_charts.hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
from research_charts.hlm_live_entry_submit_v1 import entry_allows_dependent_orders
from research_charts.hlm_live_pending_entry_v1 import (
    limit_entry_exchange_accepted,
    pending_entry_session_active,
    reconcile_pending_entry_session,
)
from research_charts.hlm_live_real_session_v1 import HlmLiveRealSession
from research_charts.hlm_symbol_guard_env_v1 import ensure_symbol_guard_env_defaults, symbol_guard_paths_audit


def test_pending_entry_active_with_order_map():
    doc = {
        "entry_submit_status": "EXCHANGE_ACCEPTED",
        "order_map": {LIVE_ENTRY_REF: {"order_id": "abc", "order_link_id": "l:test"}},
    }
    assert pending_entry_session_active(doc)
    assert not entry_allows_dependent_orders("EXCHANGE_ACCEPTED", adopt=False, long_qty=0)


def test_limit_ack_success_shape():
    assert limit_entry_exchange_accepted(
        entry_submit_status="EXCHANGE_ACCEPTED",
        adopt=False,
        entry_type="Limit",
        actual_exchange_writes=1,
    )


def test_duplicate_start_blocked(monkeypatch, tmp_path):
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_EXEC_DATA_DIR", str(tmp_path))
    from research_charts.hlm_live_real_store_v1 import save_real_session
    from research_charts.hlm_live_store_v1 import save_preview

    sym, sid = "DOGEUSDT", "hlm-doge-test-live"
    save_preview(
        {
            "symbol": sym,
            "live_setup_id": sid,
            "revision": 1,
            "strategy": {"planned_long_qty": "400", "entry_type": "Limit", "limit_price": "0.05"},
            "readiness": {"variant": "A"},
        },
        root=tmp_path,
    )
    save_real_session(
        {
            "symbol": sym,
            "live_setup_id": sid,
            "pending_entry_session_active": True,
            "entry_submit_status": "EXCHANGE_ACCEPTED",
            "order_map": {LIVE_ENTRY_REF: {"order_id": "x", "order_link_id": "l:y"}},
        },
        root=tmp_path,
    )
    sess = HlmLiveRealSession.open(sym, sid, preview_root=tmp_path)
    sess.executor = MagicMock()
    out = sess.execute_start(body={"user_confirmed_real_start": True})
    assert out.get("blocked") and out.get("reason") == "pending_entry_session_active"
    assert out.get("actual_exchange_writes") == 0


def test_reconcile_promotes_on_long_qty(monkeypatch, tmp_path):
    monkeypatch.setenv("HLM_LIVE_REAL_EXEC_DATA_DIR", str(tmp_path))
    doc = {
        "symbol": "DOGEUSDT",
        "live_setup_id": "hlm-x-live",
        "entry_submit_status": "EXCHANGE_ACCEPTED",
        "real_session_active": False,
        "order_map": {LIVE_ENTRY_REF: {"order_id": "oid1", "order_link_id": "l:z"}},
    }
    executor = MagicMock()
    executor._om_or_load.return_value = object()
    executor.reconcile_positions.return_value = {
        "positions": {"ok": True, "long": [{"size": "400", "positionIdx": 1}]}
    }
    monkeypatch.setattr(
        "research_charts.hlm_live_order_terminal_v1.resolve_order_terminal",
        lambda *a, **k: {"terminal_confirmed": False, "status": "New"},
    )
    preview = {"strategy": {"entry_type": "Limit"}}
    out = reconcile_pending_entry_session(
        symbol="DOGEUSDT",
        live_setup_id="hlm-x-live",
        doc=doc,
        executor=executor,
        preview=preview,
        preview_root=tmp_path,
        persist_preview=False,
    )
    assert out.get("promoted_to_real_session") is True
    assert out.get("entry_submit_status") == "ORDER_CONFIRMED"


def test_symbol_guard_writer_reader_same_path(monkeypatch, tmp_path):
    monkeypatch.setenv("HLM_LIVE_REAL_EXEC_DATA_DIR", str(tmp_path / "real_exec"))
    monkeypatch.delenv("HLM_SYMBOL_GUARD_PATH", raising=False)
    monkeypatch.delenv("HLM_DEV_USER_DATA_DIR", raising=False)
    ensure_symbol_guard_env_defaults()
    audit = symbol_guard_paths_audit()
    from fixed_cycle_hedge_bot.hlm_symbol_execution_guard_v1 import write_guard_symbol, _guard_path

    write_guard_symbol(symbol="DOGEUSDT", setup_id="hlm-doge", live_armed=True)
    path = _guard_path()
    assert path is not None
    assert audit["guard_path"] == str(path)
    assert path.is_file()