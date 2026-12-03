"""P1C — SIM/LIVE preview sync, stale guard, adoption sizing."""

from __future__ import annotations

import sys
from decimal import Decimal
from pathlib import Path

import pytest

DASHBOARD_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(DASHBOARD_ROOT))

from research_charts.hlm_hedge_service_v1 import assign_hedge_action  # noqa: E402
from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache  # noqa: E402
from research_charts.hlm_live_exchange_snapshot_v1 import LiveExchangeSnapshot  # noqa: E402
from research_charts.hlm_live_preview_sync_v1 import assess_preview_sync  # noqa: E402
from research_charts.hlm_live_qty_state_v1 import resolve_action_qty  # noqa: E402
from research_charts.hlm_live_service_v1 import live_prepare, live_start, live_validate, validate_preview_doc  # noqa: E402
from research_charts.hlm_live_readiness_v1 import build_readiness, compute_preview_blockers  # noqa: E402
from research_charts.workspace_session import reset_workspace_for_tests  # noqa: E402

_DOGE = {
    "symbol": "DOGEUSDT",
    "tick_size": "0.00001",
    "qty_step": "1",
    "min_order_qty": "1",
    "price_scale": 5,
}


@pytest.fixture
def p1c_env(monkeypatch, tmp_path):
    import research_charts.hlm_manual_sim_lab_v1 as lab_mod
    import research_charts.hlm_setup_registry_v1 as reg_mod
    import research_charts.workspace_session as ws_mod

    ud = tmp_path / "ud"
    preview = tmp_path / "live_preview"
    ud.mkdir(parents=True, exist_ok=True)
    preview.mkdir(parents=True, exist_ok=True)
    (ud / "sim_lab").mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("HLM_LIVE_PREVIEW_ENABLED", "1")
    monkeypatch.setenv("HLM_DEV_MODE", "1")
    monkeypatch.setenv("HLM_DEV_USER_DATA_DIR", str(ud))
    monkeypatch.setenv("HLM_LIVE_PREVIEW_DATA_DIR", str(preview))
    monkeypatch.setenv("HLM_LIVE_READINESS_MOCK", "1")
    monkeypatch.setattr(ws_mod, "USER_DATA_DIR", ud)
    monkeypatch.setattr(ws_mod, "DRAWINGS_PATH", ud / "drawings.json")
    monkeypatch.setattr(ws_mod, "SETTINGS_PATH", ud / "indicator_settings.json")
    monkeypatch.setattr(reg_mod, "_registry_path", lambda: ud / "hlm_symbol_setups.json")
    lab_mod._LAB_DIR_FN = lambda: ud / "sim_lab"
    clear_instrument_cache_for_tests()
    prime_instrument_cache("DOGEUSDT", _DOGE)
    ws = reset_workspace_for_tests()
    d = ws._trp["make_hline"](symbol="DOGEUSDT", price=float("0.051609968422450025"), created_on_timeframe="5m")
    ws.drawings.add_drawing(d)
    ws.persist_drawings()
    assign_hedge_action(ws, drawing_id=d.drawing_id, hedge_action="hedge_open_50")
    ws.persist_drawings()
    return {"ws": ws, "drawing_id": d.drawing_id, "preview": preview}


def test_retransfer_updates_price_and_drawing(p1c_env):
    ws = p1c_env["ws"]
    r1 = live_prepare(ws, {"symbol": "DOGEUSDT", "planned_long_qty": "400"})
    line1 = r1["preview"]["action_lines"][0]
    assert line1["trigger_price_exchange"] == "0.05161"
    assert r1["preview"]["sync_state"]["status"] == "SYNCED"

    # Move chart line — preview stale until re-prepare
    d = ws.drawings.get_drawing(p1c_env["drawing_id"])
    d.price = 0.05564445461435317
    ws.drawings.update_drawing(d)
    ws.persist_drawings()

    stale = assess_preview_sync(ws, r1["preview"], symbol="DOGEUSDT")
    assert stale["status"] == "STALE"

    r2 = live_prepare(ws, {"symbol": "DOGEUSDT", "planned_long_qty": "400"})
    assert not r2.get("idempotent")
    line2 = r2["preview"]["action_lines"][0]
    assert line2["sim_drawing_id"] == p1c_env["drawing_id"]
    assert line2["trigger_price_exchange"] == "0.05564"
    assert int(r2["preview"]["revision"]) >= 2
    assert r2["preview"].get("prepared_orders")
    assert r2["preview"]["start_plan"]["scenario"] in ("A", "B")
    assert r2["preview"]["exchange_writes"] == 0


def test_stale_blocks_real_start(p1c_env, monkeypatch):
    ws = p1c_env["ws"]
    live_prepare(ws, {"symbol": "DOGEUSDT", "planned_long_qty": "400"})
    d = ws.drawings.get_drawing(p1c_env["drawing_id"])
    d.price = 0.08
    ws.drawings.update_drawing(d)
    ws.persist_drawings()
    monkeypatch.setenv("HLM_LIVE_REAL_WRITES", "1")
    monkeypatch.setenv("HLM_LIVE_USER_REAL_ARMED", "1")
    out = live_start({"symbol": "DOGEUSDT"})
    assert out.get("blocked") is True or out.get("reason") == "preview_not_ready_for_start"
    assert out.get("actual_exchange_writes", 0) == 0
    assert (out.get("sync_state") or {}).get("status") == "STALE" or "PREVIEW_SIM" in str(
        out.get("validation", {}).get("exchange_blockers")
    )


def test_adoption_uses_exchange_long_not_sim_q0():
    snap = LiveExchangeSnapshot(
        symbol="DOGEUSDT",
        data_source="MOCK",
        variant="B",
        long_qty=Decimal("100"),
        short_qty=Decimal("0"),
        long_avg=None,
        short_avg=None,
        planned_q0=Decimal("400"),
        open_orders=[],
        adopt_existing_long=True,
    )
    res = resolve_action_qty(hedge_action="hedge_open_50", trigger_direction="down", snap=snap)
    assert res.ok is True
    assert res.qty == Decimal("50")


def test_existing_hedge_position_still_blocks():
    r = build_readiness(symbol="DOGEUSDT", planned_long_qty=Decimal("400"), variant="B")
    r["long_size"] = "100"
    r["short_size"] = "100"
    r["conflicts"] = ["existing_hedge_position"]
    r["data_source"] = "BYBIT_READONLY"
    preview = {
        "symbol": "DOGEUSDT",
        "status": "PREVIEW",
        "execution_locked": True,
        "live_armed": False,
        "strategy": {"planned_long_qty": "400"},
        "action_lines": [{"live_line_ref": "x", "sim_drawing_id": "d1"}],
        "readiness": r,
        "sync_state": {"status": "SYNCED", "reasons": []},
    }
    blk = compute_preview_blockers(preview)
    assert "EXCHANGE_POSITION_OR_ORDER_CONFLICT" in blk["exchange_blockers"]


def test_real_session_blocks_sim_transfer(p1c_env, monkeypatch):
    ws = p1c_env["ws"]
    live_prepare(ws, {"symbol": "DOGEUSDT", "planned_long_qty": "400", "force_refresh": False})
    sid = "hlm-dogeusdt-"
    monkeypatch.setattr(
        "research_charts.hlm_live_real_session_v1.real_session_active",
        lambda sym, live_id: True,
    )
    from research_charts.hlm_hedge_schema_v1 import HlmHedgeValidationError
    from research_charts.hlm_live_transfer_v1 import prepare_live_preview
    from research_charts.hlm_live_store_v1 import resolve_live_preview_dir

    with pytest.raises(HlmHedgeValidationError, match="real_session_active"):
        prepare_live_preview(
            ws,
            {"symbol": "DOGEUSDT", "planned_long_qty": "400", "force_refresh": True},
            preview_root=resolve_live_preview_dir(),
        )


def test_validate_reprepare_uses_exchange_snapshot(p1c_env):
    ws = p1c_env["ws"]
    live_prepare(ws, {"symbol": "DOGEUSDT", "planned_long_qty": "400"})
    out = live_validate({"symbol": "DOGEUSDT"}, session=ws)
    assert out["ok"] is True
    po = out["preview"]["prepared_orders"][0]
    assert out["preview"]["exchange_writes"] == 0
    assert po.get("prepare_only") is True
    v = validate_preview_doc(out["preview"])
    assert v["exchange_writes"] if "exchange_writes" in v else True