from __future__ import annotations

from pathlib import Path

import pytest

from research_charts.hlm_hedge_schema_v1 import (
    HlmHedgeValidationError,
    build_hedge_metadata,
    patch_hlm_overlay_payload,
    strip_hedge_metadata,
)
from research_charts.hlm_hedge_service_v1 import (
    append_real_order_map_status_lines,
    assign_hedge_action,
    clear_hedge_action,
    list_hedge_lines,
)
from research_charts.workspace_session import reset_workspace_for_tests


def _ws(tmp_path, monkeypatch):
    import research_charts.workspace_session as ws_mod
    import research_charts.hlm_setup_registry_v1 as reg_mod
    import research_charts.hlm_panel_state_v1 as panel_mod

    ud = tmp_path / "ud"
    ud.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(ws_mod, "USER_DATA_DIR", ud)
    monkeypatch.setattr(ws_mod, "DRAWINGS_PATH", ud / "drawings.json")
    monkeypatch.setattr(ws_mod, "SETTINGS_PATH", ud / "indicator_settings.json")
    monkeypatch.setattr(reg_mod, "_registry_path", lambda: ud / "hlm_symbol_setups.json")
    monkeypatch.setattr(panel_mod, "_state_path", lambda: ud / "hlm_panel_state.json")
    return reset_workspace_for_tests()


def _hline(ws, symbol="DOGEUSDT", price=0.12):
    trp = ws._trp
    d = trp["make_hline"](symbol=symbol, price=price, created_on_timeframe="5m")
    ws.drawings.add_drawing(d)
    ws.persist_drawings()
    return d.drawing_id


def test_metadata_roundtrip_and_overlay_patch(tmp_path, monkeypatch):
    ws = _ws(tmp_path, monkeypatch)
    did = _hline(ws)
    snap = assign_hedge_action(ws, drawing_id=did, hedge_action="hedge_open_50")
    d = ws.drawings.get_drawing(did)
    assert d.metadata["hedge_action"] == "hedge_open_50"
    assert d.metadata["armed"] is False
    assert d.metadata["execution_status"] == "DRAFT"
    ovs = ws.composed_overlays("DOGEUSDT", "5m")
    hov = next(o for o in ovs if (o.get("metadata") or {}).get("drawing_id") == did)
    assert "HEDGE OPEN 50%" in str(hov.get("label_text"))
    assert "↓" in str(hov.get("label_text"))
    assert hov.get("style", {}).get("color") == "#e53935"
    assert float(hov.get("style", {}).get("width") or 0) >= 2.0
    assert snap.get("hlm")
    assert snap["hlm"]["order_execution_disabled"] is True


def test_reject_unknown_action(tmp_path, monkeypatch):
    ws = _ws(tmp_path, monkeypatch)
    did = _hline(ws)
    with pytest.raises(HlmHedgeValidationError):
        assign_hedge_action(ws, drawing_id=did, hedge_action="nope")


def test_close_25_requires_direction(tmp_path, monkeypatch):
    ws = _ws(tmp_path, monkeypatch)
    did = _hline(ws)
    with pytest.raises(HlmHedgeValidationError):
        assign_hedge_action(ws, drawing_id=did, hedge_action="hedge_close_25")


def test_drag_preserves_metadata_via_price_update(tmp_path, monkeypatch):
    ws = _ws(tmp_path, monkeypatch)
    did = _hline(ws, price=0.1)
    assign_hedge_action(ws, drawing_id=did, hedge_action="re_hedge_50")
    ws.on_drag(f"{did}:line", None, 0.11, extra={})
    d = ws.drawings.get_drawing(did)
    assert float(d.price) == pytest.approx(0.11)
    assert d.metadata.get("hedge_action") == "re_hedge_50"


def test_clear_restores_plain_hline(tmp_path, monkeypatch):
    ws = _ws(tmp_path, monkeypatch)
    did = _hline(ws)
    assign_hedge_action(ws, drawing_id=did, hedge_action="emergency_exit")
    clear_hedge_action(ws, drawing_id=did)
    d = ws.drawings.get_drawing(did)
    assert "hedge_action" not in d.metadata
    patched = patch_hlm_overlay_payload(
        {"type": "line", "kind": "horizontal", "price": 0.12, "metadata": dict(d.metadata)}
    )
    assert "HEDGE" not in str(patched.get("label_text", ""))


def test_trend_line_rejected(tmp_path, monkeypatch):
    ws = _ws(tmp_path, monkeypatch)
    trp = ws._trp
    from datetime import datetime, timezone

    t0 = datetime(2024, 1, 1, tzinfo=timezone.utc)
    t1 = datetime(2024, 1, 2, tzinfo=timezone.utc)
    d = trp["make_trend"](
        symbol="DOGEUSDT",
        timestamp_a=t0,
        price_a=0.1,
        timestamp_b=t1,
        price_b=0.11,
        created_on_timeframe="5m",
    )
    ws.drawings.add_drawing(d)
    with pytest.raises(HlmHedgeValidationError):
        assign_hedge_action(ws, drawing_id=d.drawing_id, hedge_action="hedge_open_50")


def test_multiple_lines_one_setup(tmp_path, monkeypatch):
    ws = _ws(tmp_path, monkeypatch)
    d1 = _hline(ws, price=0.1)
    d2 = _hline(ws, price=0.09)
    assign_hedge_action(ws, drawing_id=d1, hedge_action="hedge_open_50")
    assign_hedge_action(
        ws, drawing_id=d2, hedge_action="hedge_close_25", trigger_direction="up"
    )
    lines = list_hedge_lines(ws, symbol="DOGEUSDT")
    assert len(lines) == 2
    assert lines[0]["hedge_setup_id"] == lines[1]["hedge_setup_id"]


def test_dev_order_routes_still_blocked(tmp_path, monkeypatch):
    import asyncio

    import httpx
    from fastapi import FastAPI

    monkeypatch.setenv("HLM_DEV_MODE", "1")
    monkeypatch.setenv(
        "HLM_DEV_POOLS_ROOT",
        "/home/telgenbuescher/projects/orders_hlm_dev",
    )
    from research_charts.api import build_router

    app = FastAPI()
    app.include_router(build_router(require_auth=lambda: {"u": "t"}, render_template=lambda *a, **k: ""))

    async def _post():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            return await client.post("/api/research/manual-long-box/prepare", json={"drawing_id": "d-x"})

    r = asyncio.run(_post())
    assert r.status_code == 403


def test_delete_hline_after_hit(tmp_path, monkeypatch):
    ws = _ws(tmp_path, monkeypatch)
    d1 = _hline(ws, price=0.1)
    d2 = _hline(ws, price=0.2)
    ws.on_hit(f"{d2}:line")
    snap = ws.delete_selected()
    assert snap["drawing_delete"]["success"] is True
    assert snap["drawing_delete"]["deleted_id"] == d2
    assert d1 in ws.drawings
    assert d2 not in ws.drawings


def test_delete_hedge_line_clears_panel_list(tmp_path, monkeypatch):
    ws = _ws(tmp_path, monkeypatch)
    did = _hline(ws)
    assign_hedge_action(ws, drawing_id=did, hedge_action="hedge_open_50")
    assert len(list_hedge_lines(ws, symbol="DOGEUSDT")) == 1
    ws.on_hit(f"{did}:line")
    ws.delete_selected()
    assert did not in ws.drawings
    assert len(list_hedge_lines(ws, symbol="DOGEUSDT")) == 0
    ws.persist_drawings()
    import research_charts.workspace_session as ws_mod

    ws2 = reset_workspace_for_tests()
    ws_mod.get_workspace = lambda: ws2  # noqa: SLF001 — test reload
    ws2._load_persisted_drawings()
    assert did not in ws2.drawings


def test_append_real_order_map_upgrades_draft_line(tmp_path, monkeypatch):
    ws = _ws(tmp_path, monkeypatch)
    did = _hline(ws, price=0.04908)
    assign_hedge_action(ws, drawing_id=did, hedge_action="hedge_close_25", trigger_direction="up")
    draft_lines = list_hedge_lines(ws, symbol="DOGEUSDT")
    assert len(draft_lines) == 1
    assert draft_lines[0]["execution_status"] == "DRAFT"
    sess_doc = {
        "real_session_active": True,
        "order_map": {
            "ll-tp1": {
                "hedge_action": "hedge_close_25",
                "drawing_id": did,
                "order_id": "tp-order-uuid",
                "confirmed_trigger_price": "0.0492",
            }
        },
    }
    merged = append_real_order_map_status_lines(
        ws, symbol="DOGEUSDT", session_doc=sess_doc, lines=draft_lines
    )
    assert len(merged) == 1
    row = merged[0]
    assert row["execution_status"] == "ACTIVE"
    assert row["exchange_order_id"] == "tp-order-uuid"
    assert row["exchange_trigger_price"] == "0.0492"


def test_validate_metadata_helper():
    meta = build_hedge_metadata(
        hedge_setup_id="hlm-doge-abc",
        hedge_action="combined_tp",
    )
    validate = build_hedge_metadata(
        hedge_setup_id=meta["hedge_setup_id"],
        hedge_action=meta["hedge_action"],
        trigger_direction=meta["trigger_direction"],
        preserve=meta,
    )
    assert validate["trigger_direction"] == "up"
    stripped = strip_hedge_metadata(validate)
    assert "hedge_action" not in stripped