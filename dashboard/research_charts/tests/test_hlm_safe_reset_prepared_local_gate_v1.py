"""Prepared-local RESET gate — WS exception when REST flat and execution locked."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

DASHBOARD_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(DASHBOARD_ROOT))

from research_charts.hlm_hedge_schema_v1 import HlmHedgeValidationError  # noqa: E402
from research_charts.hlm_live_service_v1 import live_safe_reset_setup  # noqa: E402
from research_charts.hlm_safe_reset_setup_v1 import (  # noqa: E402
    assess_safe_reset_flat_gate,
    safe_reset_setup,
)
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation  # noqa: E402
from research_charts.workspace_session import reset_workspace_for_tests  # noqa: E402

_CANON = "hlm-dogeusdt-baee881d"
_FIXTURE = Path(__file__).resolve().parent / "fixtures" / "hlm_canonical_setup_isolation_v1"
_TG24_FIXTURE = Path(__file__).resolve().parent / "fixtures" / "hlm_safe_reset_tg24_idle_opening_latch_v1.json"


def _tg24_session() -> dict:
    return json.loads(_TG24_FIXTURE.read_text(encoding="utf-8"))


def _mock_tg24_session(monkeypatch) -> dict:
    doc = _tg24_session()

    def _load(*_a, **_k):
        return json.loads(json.dumps(doc))

    monkeypatch.setattr("research_charts.hlm_live_real_store_v1.load_real_session", _load)
    return doc


def _flat_exchange_mocks(monkeypatch) -> None:
    monkeypatch.setattr(
        "research_charts.hlm_bybit_readonly_v1.private_read_status",
        lambda: {"ok": True},
    )
    monkeypatch.setattr(
        "research_charts.hlm_bybit_readonly_v1.fetch_positions",
        lambda sym: {"ok": True, "long": [], "short": []},
    )
    monkeypatch.setattr(
        "research_charts.hlm_bybit_readonly_v1.fetch_open_orders",
        lambda sym: {"ok": True, "orders": []},
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_real_store_v1.load_real_session",
        lambda *a, **k: None,
    )


def _worker_ws_disconnected(monkeypatch) -> None:
    monkeypatch.setattr(
        "research_charts.hlm_safe_reset_setup_v1._load_worker_status_snapshot",
        lambda: (
            {
                "worker_online": True,
                "ws": {"connected": False, "authenticated": True},
            },
            [],
        ),
    )


def _worker_ws_connected(monkeypatch) -> None:
    monkeypatch.setattr(
        "research_charts.hlm_safe_reset_setup_v1._load_worker_status_snapshot",
        lambda: (
            {
                "worker_online": True,
                "ws": {"connected": True, "authenticated": True},
            },
            [],
        ),
    )


def test_prepared_local_gate_ok_ws_disconnected_rest_flat(monkeypatch):
    monkeypatch.delenv("HLM_TEST_ISOLATION_ACTIVE", raising=False)
    _flat_exchange_mocks(monkeypatch)
    _worker_ws_disconnected(monkeypatch)
    gate = assess_safe_reset_flat_gate(symbol="DOGEUSDT")
    assert gate.get("ok") is True
    assert gate.get("gate_profile") == "prepared_local"
    assert "worker:ws_not_ready" not in (gate.get("blockers") or [])


def test_exchange_lifecycle_requires_ws_when_rest_flat_but_real_armed(monkeypatch):
    monkeypatch.delenv("HLM_TEST_ISOLATION_ACTIVE", raising=False)
    _flat_exchange_mocks(monkeypatch)
    _worker_ws_disconnected(monkeypatch)
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    gate = assess_safe_reset_flat_gate(symbol="DOGEUSDT")
    assert gate.get("ok") is False
    assert gate.get("gate_profile") == "exchange_lifecycle"
    assert "worker:ws_not_ready" in (gate.get("blockers") or [])


def test_rest_failure_blocks_reset(monkeypatch):
    monkeypatch.delenv("HLM_TEST_ISOLATION_ACTIVE", raising=False)
    _worker_ws_disconnected(monkeypatch)

    def _bad_positions(sym):
        return {"ok": False}

    monkeypatch.setattr("research_charts.hlm_bybit_readonly_v1.private_read_status", lambda: {"ok": True})
    monkeypatch.setattr("research_charts.hlm_bybit_readonly_v1.fetch_positions", _bad_positions)
    monkeypatch.setattr(
        "research_charts.hlm_bybit_readonly_v1.fetch_open_orders",
        lambda sym: {"ok": True, "orders": []},
    )
    gate = assess_safe_reset_flat_gate(symbol="DOGEUSDT")
    assert gate.get("ok") is False
    assert "exchange:positions_unavailable" in (gate.get("blockers") or [])


def test_open_orders_block_prepared_local(monkeypatch):
    monkeypatch.delenv("HLM_TEST_ISOLATION_ACTIVE", raising=False)
    _worker_ws_disconnected(monkeypatch)
    monkeypatch.setattr("research_charts.hlm_bybit_readonly_v1.private_read_status", lambda: {"ok": True})
    monkeypatch.setattr(
        "research_charts.hlm_bybit_readonly_v1.fetch_positions",
        lambda sym: {"ok": True, "long": [], "short": []},
    )
    monkeypatch.setattr(
        "research_charts.hlm_bybit_readonly_v1.fetch_open_orders",
        lambda sym: {"ok": True, "orders": [{"orderId": "x"}]},
    )
    gate = assess_safe_reset_flat_gate(symbol="DOGEUSDT")
    assert gate.get("ok") is False
    assert "exchange:open_orders_present" in (gate.get("blockers") or [])


def test_real_session_blocks_prepared_local(monkeypatch):
    monkeypatch.delenv("HLM_TEST_ISOLATION_ACTIVE", raising=False)
    _flat_exchange_mocks(monkeypatch)
    _worker_ws_disconnected(monkeypatch)
    monkeypatch.setattr(
        "research_charts.hlm_live_real_store_v1.load_real_session",
        lambda *a, **k: {"real_session_active": True},
    )
    gate = assess_safe_reset_flat_gate(symbol="DOGEUSDT")
    assert gate.get("ok") is False
    assert "session:real_session_active" in (gate.get("blockers") or [])


def test_ws_connected_retains_exchange_lifecycle_profile(monkeypatch):
    monkeypatch.delenv("HLM_TEST_ISOLATION_ACTIVE", raising=False)
    _flat_exchange_mocks(monkeypatch)
    _worker_ws_connected(monkeypatch)
    gate = assess_safe_reset_flat_gate(symbol="DOGEUSDT")
    assert gate.get("ok") is True
    assert gate.get("gate_profile") == "exchange_lifecycle"


def test_safe_reset_uses_serialized_setup_source_contract():
    text = (DASHBOARD_ROOT / "research_charts" / "hlm_safe_reset_setup_v1.py").read_text(encoding="utf-8")
    assert "with serialized_setup(sym, sid, blocking=True)" in text
    assert "workspace_session=session" in text


@pytest.fixture
def prepared_reset_env(monkeypatch, tmp_path):
    iso = apply_hlm_test_isolation(monkeypatch, tmp_path)
    monkeypatch.delenv("HLM_TEST_ISOLATION_ACTIVE", raising=False)
    monkeypatch.setenv("HLM_TEST_ALLOW_EXCHANGE_MOCK", "1")
    monkeypatch.setenv("HLM_LIVE_PREVIEW_ENABLED", "1")
    monkeypatch.setenv("HLM_LIVE_READINESS_MOCK", "1")
    (iso["sim"] / "hlm_symbol_setups.json").write_text(json.dumps({"DOGEUSDT": _CANON}), encoding="utf-8")
    ws = reset_workspace_for_tests()
    monkeypatch.setattr(
        "research_charts.hlm_safe_reset_setup_v1.resolve_live_preview_dir",
        lambda: iso["preview"],
    )
    _flat_exchange_mocks(monkeypatch)
    _worker_ws_disconnected(monkeypatch)
    monkeypatch.setattr(
        "research_charts.hlm_safe_reset_setup_v1._archive_dir",
        lambda: tmp_path / "arch",
    )
    from research_charts.hlm_hedge_service_v1 import assign_hedge_action

    d = ws._trp["make_hline"](symbol="DOGEUSDT", price=0.046, created_on_timeframe="5m")
    ws.drawings.add_drawing(d)
    ws.persist_drawings()
    assign_hedge_action(ws, drawing_id=d.drawing_id, hedge_action="hedge_open_50", trigger_direction="down")
    plain = ws._trp["make_hline"](symbol="DOGEUSDT", price=0.05, created_on_timeframe="5m")
    ws.drawings.add_drawing(plain)
    ws.persist_drawings()
    return {"ws": ws, "preview_root": iso["preview"], "hlm_id": d.drawing_id, "plain_id": plain.drawing_id}


def test_prepared_local_reset_succeeds_ws_disconnected(prepared_reset_env):
    ws = prepared_reset_env["ws"]
    out = live_safe_reset_setup(ws, {"symbol": "DOGEUSDT", "confirm": True, "planned_long_qty": "400"})
    assert out["ok"] is True
    assert out.get("gate_profile") == "prepared_local"
    assert out["flat_gate"].get("gate_profile") == "prepared_local"
    assert out["removed_sim_hedge_lines"] >= 1
    assert ws.drawings.get_drawing(prepared_reset_env["plain_id"]) is not None


def test_in_flight_preview_action_line_blocks_prepared_local(prepared_reset_env, monkeypatch):
    from research_charts.hlm_live_store_v1 import save_preview

    ws = prepared_reset_env["ws"]
    preview_root = prepared_reset_env["preview_root"]
    monkeypatch.setattr(
        "research_charts.hlm_safe_reset_setup_v1.resolve_live_preview_dir",
        lambda: preview_root,
    )
    sid = "hlm-dogeusdt-baee881d-live"
    preview = {
        "symbol": "DOGEUSDT",
        "live_setup_id": sid,
        "hedge_setup_id": _CANON,
        "revision": 1,
        "action_lines": [{"hedge_action": "hedge_open_50", "exchange_status": "SUBMITTING"}],
    }
    save_preview(preview, root=preview_root)
    gate = assess_safe_reset_flat_gate(symbol="DOGEUSDT", workspace_session=ws)
    assert gate.get("ok") is False
    assert "preview:in_flight_action_line" in (gate.get("blockers") or [])


def test_reset_blocked_when_gate_exchange_orders(prepared_reset_env, monkeypatch):
    ws = prepared_reset_env["ws"]
    monkeypatch.setattr(
        "research_charts.hlm_bybit_readonly_v1.fetch_open_orders",
        lambda sym: {"ok": True, "orders": [{"orderId": "1"}]},
    )
    with pytest.raises(HlmHedgeValidationError, match="blocked"):
        safe_reset_setup(ws, {"symbol": "DOGEUSDT", "confirm": True})


def test_tg24_historical_opening_latch_prepared_local_permitted(monkeypatch):
    monkeypatch.delenv("HLM_TEST_ISOLATION_ACTIVE", raising=False)
    _flat_exchange_mocks(monkeypatch)
    _worker_ws_disconnected(monkeypatch)
    _mock_tg24_session(monkeypatch)
    gate = assess_safe_reset_flat_gate(symbol="DOGEUSDT")
    assert gate.get("ok") is True
    assert gate.get("gate_profile") == "prepared_local"
    assert gate.get("historical_opening_writes_latch_non_blocking") is True
    assert "session:opening_writes_blocked" not in (gate.get("blockers") or [])
    assert gate.get("historical_opening_writes_latch_diagnostic")


def test_historical_latch_blocks_with_active_real_session(monkeypatch):
    monkeypatch.delenv("HLM_TEST_ISOLATION_ACTIVE", raising=False)
    _flat_exchange_mocks(monkeypatch)
    _worker_ws_disconnected(monkeypatch)
    doc = _tg24_session()
    doc["real_session_active"] = True
    doc["hlm_main_state"] = "S8_HEDGE_CYCLE_ACTIVE"
    doc["entry_submit_status"] = "ORDER_CONFIRMED"
    monkeypatch.setattr(
        "research_charts.hlm_live_real_store_v1.load_real_session",
        lambda *a, **k: json.loads(json.dumps(doc)),
    )
    gate = assess_safe_reset_flat_gate(symbol="DOGEUSDT")
    assert gate.get("ok") is False
    assert "session:real_session_active" in (gate.get("blockers") or [])


def test_historical_latch_blocks_with_exit_reconciliation_active(monkeypatch):
    monkeypatch.delenv("HLM_TEST_ISOLATION_ACTIVE", raising=False)
    _flat_exchange_mocks(monkeypatch)
    _worker_ws_disconnected(monkeypatch)
    doc = _tg24_session()
    doc["hlm_exit_reconciliation_active"] = True
    monkeypatch.setattr(
        "research_charts.hlm_live_real_store_v1.load_real_session",
        lambda *a, **k: json.loads(json.dumps(doc)),
    )
    gate = assess_safe_reset_flat_gate(symbol="DOGEUSDT")
    assert gate.get("ok") is False
    assert "session:opening_writes_blocked" in (gate.get("blockers") or [])


def test_historical_latch_blocks_when_rest_not_flat(monkeypatch):
    monkeypatch.delenv("HLM_TEST_ISOLATION_ACTIVE", raising=False)
    _worker_ws_disconnected(monkeypatch)
    _mock_tg24_session(monkeypatch)
    monkeypatch.setattr(
        "research_charts.hlm_bybit_readonly_v1.private_read_status",
        lambda: {"ok": True},
    )
    monkeypatch.setattr(
        "research_charts.hlm_bybit_readonly_v1.fetch_positions",
        lambda sym: {"ok": True, "long": [{"size": "10"}], "short": []},
    )
    monkeypatch.setattr(
        "research_charts.hlm_bybit_readonly_v1.fetch_open_orders",
        lambda sym: {"ok": True, "orders": []},
    )
    gate = assess_safe_reset_flat_gate(symbol="DOGEUSDT")
    assert gate.get("ok") is False
    assert "exchange:long_not_flat" in (gate.get("blockers") or [])


def test_safe_reset_does_not_persist_real_session_opening_writes_latch():
    text = (DASHBOARD_ROOT / "research_charts" / "hlm_safe_reset_setup_v1.py").read_text(encoding="utf-8")
    assert "persist_real_session" not in text
    assert "save_real_session" not in text


def test_tg24_historical_latch_unchanged_after_prepared_local_reset(prepared_reset_env, monkeypatch):
    doc = _tg24_session()
    monkeypatch.setattr(
        "research_charts.hlm_live_real_store_v1.load_real_session",
        lambda *a, **k: json.loads(json.dumps(doc)),
    )
    ws = prepared_reset_env["ws"]
    before = doc.get("opening_writes_blocked")
    out = live_safe_reset_setup(ws, {"symbol": "DOGEUSDT", "confirm": True, "planned_long_qty": "400"})
    assert out["ok"] is True
    assert out.get("gate_profile") == "prepared_local"
    assert doc.get("opening_writes_blocked") == before is True