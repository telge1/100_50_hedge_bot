"""RESET SETUP — purge HLM setup hlines when REST flat gate confirms 0 orders (stale ACTIVE metadata)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

DASHBOARD_ROOT = Path(__file__).resolve().parents[2]
REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(DASHBOARD_ROOT))

from research_charts.hlm_hedge_schema_v1 import HlmHedgeValidationError  # noqa: E402
from research_charts.hlm_hedge_service_v1 import (  # noqa: E402
    assign_hedge_action,
    list_hedge_lines,
    should_purge_safe_reset_setup_hline,
)
from research_charts.hlm_safe_reset_setup_v1 import safe_reset_setup  # noqa: E402
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation  # noqa: E402
from research_charts.workspace_session import reset_workspace_for_tests  # noqa: E402

_CANON = "hlm-dogeusdt-baee881d"
_LIVE = f"{_CANON}-live"


@pytest.fixture
def reset_flat_env(tmp_path, monkeypatch):
    iso = apply_hlm_test_isolation(monkeypatch, tmp_path / "iso")
    ws = reset_workspace_for_tests()
    monkeypatch.setenv("HLM_LIVE_PREVIEW_ENABLED", "1")
    monkeypatch.setattr(
        "research_charts.hlm_safe_reset_setup_v1._live_exchange_gate_reads_allowed",
        lambda: True,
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
        "research_charts.hlm_bybit_readonly_v1.private_read_status",
        lambda: {"private_read_enabled": True},
    )
    monkeypatch.setattr(
        "research_charts.hlm_worker_status_v1.load_worker_status",
        lambda: {
            "worker_online": True,
            "ws": {"connected": True, "authenticated": True},
            "last_execution_fault": None,
        },
    )
    yield {"ws": ws, **iso}
    reset_workspace_for_tests()


def _stale_active_hedge_open(ws, *, price: float = 0.04873) -> str:
    d = ws._trp["make_hline"](symbol="DOGEUSDT", price=float(price), created_on_timeframe="5m")
    ws.drawings.add_drawing(d)
    ws.persist_drawings()
    assign_hedge_action(ws, drawing_id=d.drawing_id, hedge_action="hedge_open_50", trigger_direction="down")
    drawing = ws.drawings.get_drawing(d.drawing_id)
    meta = dict(drawing.metadata or {})
    meta.update(
        {
            "hedge_setup_id": _LIVE,
            "execution_status": "ACTIVE",
            "owner": "HLM_REAL",
            "ownership": "HLM_LIVE_PREVIEW",
            "exchange_status": "ACTIVE",
            "hlm_exchange_order_id": "7e5b0bc1-b32d-407a-a026-f297edfb7bed",
            "live_line_ref": "ll-stale-active-test",
        }
    )
    ws.drawings.update_drawing(ws._trp["dc_replace"](drawing, metadata=meta))
    ws.persist_drawings()
    return d.drawing_id


def _manual_chart_hline(ws) -> str:
    d = ws._trp["make_hline"](symbol="DOGEUSDT", price=0.04227, created_on_timeframe="1h")
    ws.drawings.add_drawing(d)
    ws.persist_drawings()
    return d.drawing_id


def test_should_purge_allows_stale_active_when_rest_flat_confirmed():
    meta = {
        "hedge_action": "hedge_open_50",
        "hedge_setup_id": _LIVE,
        "execution_status": "ACTIVE",
        "hlm_exchange_order_id": "ord-1",
    }
    assert (
        should_purge_safe_reset_setup_hline(
            meta, hedge_setup_id=_CANON, symbol="DOGEUSDT", live_setup_id=_LIVE
        )
        is False
    )
    assert (
        should_purge_safe_reset_setup_hline(
            meta,
            hedge_setup_id=_CANON,
            symbol="DOGEUSDT",
            live_setup_id=_LIVE,
            rest_exchange_confirmed_flat=True,
        )
        is True
    )


def test_safe_reset_removes_stale_active_and_other_hlm_lines_preserves_manual(reset_flat_env, monkeypatch, tmp_path):
    ws = reset_flat_env["ws"]
    stale_id = _stale_active_hedge_open(ws)
    manual_id = _manual_chart_hline(ws)

    for action, price in (
        ("hedge_close_25", 0.04778),
        ("re_hedge_50", 0.04771),
        ("initial_long_tp", 0.04910),
    ):
        d = ws._trp["make_hline"](symbol="DOGEUSDT", price=price, created_on_timeframe="5m")
        ws.drawings.add_drawing(d)
        ws.persist_drawings()
        assign_hedge_action(ws, drawing_id=d.drawing_id, hedge_action=action, trigger_direction="down")
        drawing = ws.drawings.get_drawing(d.drawing_id)
        meta = dict(drawing.metadata or {})
        meta["hedge_setup_id"] = _CANON
        ws.drawings.update_drawing(ws._trp["dc_replace"](drawing, metadata=meta))
        ws.persist_drawings()

    monkeypatch.setattr(
        "research_charts.hlm_safe_reset_setup_v1._archive_dir",
        lambda: tmp_path / "arch",
    )
    out = safe_reset_setup(ws, {"symbol": "DOGEUSDT", "confirm": True, "planned_long_qty": "500"})
    assert out["ok"] is True
    assert stale_id in (out.get("removed_drawing_ids") or [])
    assert out["removed_sim_hedge_lines"] >= 4
    assert list_hedge_lines(ws, symbol="DOGEUSDT") == []
    assert ws.drawings.get_drawing(manual_id) is not None


def test_safe_reset_non_flat_keeps_exchange_binding_protection(reset_flat_env, monkeypatch):
    ws = reset_flat_env["ws"]
    stale_id = _stale_active_hedge_open(ws)
    monkeypatch.setattr(
        "research_charts.hlm_bybit_readonly_v1.fetch_open_orders",
        lambda sym: {"ok": True, "orders": [{"orderId": "live-1"}]},
    )
    with pytest.raises(HlmHedgeValidationError, match="blocked"):
        safe_reset_setup(ws, {"symbol": "DOGEUSDT", "confirm": True})
    assert ws.drawings.get_drawing(stale_id) is not None