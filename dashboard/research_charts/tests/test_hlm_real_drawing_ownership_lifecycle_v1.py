"""Stale HLM_REAL hedge drawing → HLM_SIM prepared release (flat reconcile path)."""

from __future__ import annotations

import json
from decimal import Decimal
from unittest.mock import MagicMock

import pytest

from research_charts.hlm_drawing_ownership_v1 import HLM_SIM_OWNER
from research_charts.hlm_hedge_schema_v1 import HlmHedgeValidationError
from research_charts.hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
from research_charts.hlm_live_drawing_ownership_release_v1 import (
    assess_stale_real_hedge_drawing_release,
    maybe_repair_stale_real_hedge_drawings,
    release_hedge_drawing_to_sim_prepared,
    release_stale_real_hedge_drawings_for_preview,
)
from research_charts.hlm_live_drawing_ref_v1 import assert_sim_source_drawing
from research_charts.hlm_live_flat_position_reconcile_v1 import FLAT_RECONCILE_STATUS, reconcile_flat_position_lifecycle_session
from research_charts.hlm_live_preview_sync_v1 import sync_preview_strategy_limit_from_prepared_bundle
from research_charts.hlm_live_service_v1 import live_drag
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation
from research_charts.workspace_session import reset_workspace_for_tests


def _flat_snap(**kw):
    base = {
        "ok": True,
        "long_qty": 0.0,
        "short_qty": 0.0,
        "open_orders_total": 0,
        "entry_open_matches": 0,
    }
    base.update(kw)
    return base


def _stale_open_meta(order_id: str = "old-hedge-1", price: str = "0.04557"):
    return {
        "hedge_schema_version": 1,
        "hedge_setup_id": "hlm-doge-ownership",
        "hedge_action": "hedge_open_50",
        "trigger_direction": "down",
        "owner": "HLM_REAL",
        "execution_status": "ACTIVE",
        "armed": True,
        "hlm_exchange_order_id": order_id,
        "hlm_exchange_trigger_price": price,
        "hlm_exchange_order_link_id": "h:bb600d70:testlink",
    }


def _seed_stale_open(ws, *, price: float = 0.04557) -> str:
    d = ws._trp["make_hline"](symbol="DOGEUSDT", price=price, created_on_timeframe="5m")
    ws.drawings.add_drawing(d)
    updated = ws._trp["dc_replace"](d, metadata=_stale_open_meta(price=str(price)))
    ws.drawings.update_drawing(updated)
    ws.persist_drawings()
    return str(updated.drawing_id)


@pytest.fixture
def ownership_env(monkeypatch, tmp_path):
    iso = apply_hlm_test_isolation(monkeypatch, tmp_path)
    monkeypatch.setenv("HLM_TEST_ALLOW_EXCHANGE_MOCK", "1")
    monkeypatch.setenv("HLM_LIVE_PREVIEW_ENABLED", "1")
    from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache

    clear_instrument_cache_for_tests()
    prime_instrument_cache(
        "DOGEUSDT",
        {"symbol": "DOGEUSDT", "tick_size": "0.00001", "qty_step": "1", "min_order_qty": "1", "price_scale": 5},
    )
    ws = reset_workspace_for_tests()
    sym, sid = "DOGEUSDT", "hlm-doge-ownership-live"
    did = _seed_stale_open(ws)
    preview = {
        "symbol": sym,
        "live_setup_id": sid,
        "hedge_setup_id": "hlm-doge-ownership",
        "status": "PREVIEW",
        "revision": 4,
        "strategy": {"entry_type": "Limit", "planned_long_qty": "400", "limit_price": None},
        "action_lines": [
            {
                "live_line_ref": "ll-open",
                "sim_drawing_id": did,
                "hedge_action": "hedge_open_50",
                "trigger_direction": "down",
                "trigger_price_exchange": "0.04557",
                "trigger_price_raw": "0.04557",
            }
        ],
    }
    session = {
        "symbol": sym,
        "live_setup_id": sid,
        "real_session_active": False,
        "order_map": {},
        "entry_submit_status": FLAT_RECONCILE_STATUS,
    }
    from research_charts.hlm_live_store_v1 import save_preview

    preview["action_lines"][0]["sim_drawing_id"] = did
    save_preview(preview, root=iso["preview"])
    return {"ws": ws, "preview": preview, "session": session, "drawing_id": did, "iso": iso, "sym": sym, "sid": sid}


def test_assert_sim_accepts_live_lane_real_drawing(ownership_env):
    """P1 lane policy: HLM_REAL on chart is LIVE lane, not rejected by assert_sim_source_drawing."""
    ws = ownership_env["ws"]
    assert_sim_source_drawing(ws, drawing_id=ownership_env["drawing_id"], symbol="DOGEUSDT")


def test_assert_sim_rejects_corrupt_sim_owner(ownership_env):
    ws = ownership_env["ws"]
    did = ownership_env["drawing_id"]
    d = ws.drawings.get_drawing(did)
    meta = dict(d.metadata or {})
    meta["owner"] = HLM_SIM_OWNER
    meta["hedge_setup_id"] = "hlm-doge-ownership"
    updated = ws._trp["dc_replace"](d, metadata=meta)
    ws.drawings.update_drawing(updated)
    ws.persist_drawings()
    corrupt = dict(ws.drawings.get_drawing(did).metadata or {})
    corrupt["owner"] = "HLM_CORRUPT"
    ws.drawings.update_drawing(ws._trp["dc_replace"](ws.drawings.get_drawing(did), metadata=corrupt))
    ws.persist_drawings()
    with pytest.raises(HlmHedgeValidationError, match="invalid drawing ownership for SIM source"):
        assert_sim_source_drawing(ws, drawing_id=did, symbol="DOGEUSDT")


def test_release_restores_sim_and_preview_drag(ownership_env, monkeypatch):
    ws = ownership_env["ws"]
    monkeypatch.setattr(
        "research_charts.hlm_live_drawing_ownership_release_v1._resolve_order_terminal_readonly",
        lambda *a, **k: {"ok": True, "terminal_confirmed": True, "status": "Cancelled"},
    )
    out = release_stale_real_hedge_drawings_for_preview(
        ws,
        symbol=ownership_env["sym"],
        live_setup_id=ownership_env["sid"],
        session=ownership_env["session"],
        preview=ownership_env["preview"],
        open_orders=[],
        executor=MagicMock(),
    )
    assert len(out["released"]) == 1
    assert not out["blocked"]
    meta = dict(ws.drawings.get_drawing(ownership_env["drawing_id"]).metadata or {})
    assert meta.get("owner") == HLM_SIM_OWNER
    assert "hlm_exchange_order_id" not in meta
    assert_sim_source_drawing(ws, drawing_id=ownership_env["drawing_id"], symbol="DOGEUSDT")
    monkeypatch.setattr(
        "research_charts.hlm_live_trigger_guard_v1.trigger_block_for_last_price",
        lambda **kw: None,
    )
    drag = live_drag(
        ws,
        {
            "symbol": "DOGEUSDT",
            "live_setup_id": ownership_env["sid"],
            "sim_drawing_id": ownership_env["drawing_id"],
            "trigger_price": "0.04528",
            "revision": ownership_env["preview"]["revision"],
        },
    )
    assert drag.get("ok") is True


def test_negative_open_order_blocks_release(ownership_env, monkeypatch):
    ws = ownership_env["ws"]
    monkeypatch.setattr(
        "research_charts.hlm_live_drawing_ownership_release_v1._resolve_order_terminal_readonly",
        lambda *a, **k: {"ok": False, "terminal_confirmed": False, "status": "Untriggered"},
    )
    elig = assess_stale_real_hedge_drawing_release(
        session=ownership_env["session"],
        drawing_meta=_stale_open_meta(),
        live_line_ref="ll-open",
        order_map={},
        open_orders=[{"orderId": "old-hedge-1", "orderStatus": "Untriggered"}],
        order_terminal={"ok": False, "terminal_confirmed": False},
    )
    assert elig["blocked"] and elig["reason"] == "exchange_order_still_open"


def test_order_map_binding_blocks_release(ownership_env):
    elig = assess_stale_real_hedge_drawing_release(
        session=ownership_env["session"],
        drawing_meta=_stale_open_meta(),
        live_line_ref="ll-open",
        order_map={"ll-open": {"order_id": "x"}},
        open_orders=[],
    )
    assert elig["blocked"] and elig["reason"] == "order_map_still_bound"


def test_maybe_repair_after_flat(ownership_env, monkeypatch):
    ws = ownership_env["ws"]
    monkeypatch.setattr(
        "research_charts.hlm_live_drawing_ownership_release_v1._resolve_order_terminal_readonly",
        lambda *a, **k: {"ok": True, "terminal_confirmed": True, "status": "Cancelled"},
    )
    repair = maybe_repair_stale_real_hedge_drawings(
        ws,
        symbol=ownership_env["sym"],
        live_setup_id=ownership_env["sid"],
        session=ownership_env["session"],
        preview=ownership_env["preview"],
        exchange_snapshot=_flat_snap(),
        open_orders=[],
        executor=MagicMock(),
    )
    assert repair and repair.get("released")


def test_preview_drag_jsonresponse_handler_pattern(ownership_env):
    """Exception path must not hit JSONResponse UnboundLocalError (regression)."""
    from fastapi.responses import JSONResponse

    from research_charts.hlm_hedge_schema_v1 import HlmHedgeValidationError
    from research_charts.hlm_live_service_v1 import live_drag

    def api_like_handler(body):
        from fastapi.responses import JSONResponse

        try:
            return live_drag(ownership_env["ws"], body)
        except HlmHedgeValidationError as exc:
            detail = {
                "ok": False,
                "chart_rollback": True,
                "message": str(exc),
                "revert_price": "0.04557",
            }
            return JSONResponse(detail, status_code=400)

    resp = api_like_handler(
        {
            "symbol": "DOGEUSDT",
            "sim_drawing_id": ownership_env["drawing_id"],
            "trigger_price": "0.04520",
        }
    )
    assert isinstance(resp, JSONResponse)
    assert resp.status_code == 400


def test_sync_limit_from_prepared_bundle(monkeypatch, ownership_env):
    from research_charts.hlm_manual_sim_lab_v1 import SimLabBundle, save_bundle

    preview = dict(ownership_env["preview"])
    bundle = SimLabBundle(
        symbol="DOGEUSDT",
        hedge_setup_id="hlm-doge-ownership",
        sim_setup_id="hlm-doge-ownership-manual-sim",
        pending_entry={
            "status": "PREPARED_SIM",
            "order_type": "Limit",
            "qty": "400",
            "limit_price": "0.04591",
        },
    )
    save_bundle(bundle)
    assert sync_preview_strategy_limit_from_prepared_bundle(preview, symbol="DOGEUSDT") is True
    assert preview["strategy"]["limit_price"] == "0.04591"