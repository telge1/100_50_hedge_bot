"""Prepared-local drawing persistence vs exchange trigger placeability."""

from __future__ import annotations

import sys
import threading
import time
from decimal import Decimal
from pathlib import Path

import pytest

DASHBOARD_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(DASHBOARD_ROOT))

from research_charts.hlm_hedge_schema_v1 import HlmHedgeValidationError, EXECUTION_STATUS_DRAFT  # noqa: E402
from research_charts.hlm_hedge_service_v1 import assign_hedge_action  # noqa: E402
from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache  # noqa: E402
from research_charts.hlm_live_partial_tp_amend_preflight_v1 import partial_tp_amend_preflight  # noqa: E402
from research_charts.hlm_live_price_snapshot_v1 import LivePriceSnapshot  # noqa: E402
from research_charts.hlm_live_preview_line_lifecycle_v1 import add_preview_line_from_chart  # noqa: E402
from research_charts.hlm_live_finalize_v1 import FINALIZE_SYNC, finalize_preview_from_session  # noqa: E402
from research_charts.hlm_live_store_v1 import save_preview  # noqa: E402
from research_charts.hlm_live_service_v1 import live_drag, live_prepare  # noqa: E402
from research_charts.hlm_live_store_v1 import load_preview  # noqa: E402
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation  # noqa: E402
from research_charts.workspace_session import reset_workspace_for_tests  # noqa: E402

_DOGE = {
    "symbol": "DOGEUSDT",
    "tick_size": "0.00001",
    "qty_step": "1",
    "min_order_qty": "1",
    "min_notional_value": "5",
    "price_scale": 5,
}
_CANON = "hlm-dogeusdt-baee881d"
_SID = f"{_CANON}-live"
_LAST = Decimal("0.04850")


@pytest.fixture
def place_env(monkeypatch, tmp_path):
    iso = apply_hlm_test_isolation(monkeypatch, tmp_path)
    monkeypatch.setenv("HLM_LIVE_PREVIEW_ENABLED", "1")
    monkeypatch.setenv("HLM_LIVE_READINESS_MOCK", "1")
    clear_instrument_cache_for_tests()
    prime_instrument_cache("DOGEUSDT", _DOGE)
    monkeypatch.setattr(
        "research_charts.hlm_live_real_session_v1.real_session_active",
        lambda *a, **k: False,
    )
    def _last_snap(sym, **kw):
        return LivePriceSnapshot(
            sym.upper(),
            _LAST,
            Decimal("0.04850"),
            "test",
            time.time(),
        )

    monkeypatch.setattr(
        "research_charts.hlm_live_price_snapshot_v1.fetch_live_price_snapshot",
        _last_snap,
    )
    monkeypatch.setattr(
        "research_charts.hlm_live_preview_drag_v1.fetch_live_price_snapshot",
        _last_snap,
    )
    for mod in (
        "research_charts.hlm_prepared_local_drawing_mutation_v1",
        "research_charts.hlm_live_order_prepare_v1",
    ):
        monkeypatch.setattr(f"{mod}.fetch_live_price_snapshot", _last_snap, raising=False)
    ws = reset_workspace_for_tests()
    monkeypatch.setattr(
        "research_charts.hlm_live_setup_reset_state_v1.load_setup_reset_state",
        lambda *a, **k: None,
    )
    return {"ws": ws, "preview_root": iso["preview"], "exec_root": iso.get("exec")}


def _mock_flat_session(monkeypatch):
    monkeypatch.setattr(
        "research_charts.hlm_live_real_store_v1.load_real_session",
        lambda sym, sid, root=None: {
            "symbol": sym,
            "live_setup_id": sid,
            "hlm_main_state": "S0_IDLE",
            "entry_submit_status": "ENTRY_POSITION_FLAT_RECONCILED",
            "order_map": {},
            "opening_writes_blocked": True,
            "trade_generation": 24,
        },
    )


def _prepare_with_close(place_env, monkeypatch) -> dict:
    _mock_flat_session(monkeypatch)
    ws = place_env["ws"]
    prep = live_prepare(
        ws,
        {
            "symbol": "DOGEUSDT",
            "planned_long_qty": "500",
            "entry_type": "Market",
        },
    )
    assert prep["ok"] is True
    sid = str(prep["preview"]["live_setup_id"])
    place_env["live_setup_id"] = sid
    d = ws._trp["make_hline"](symbol="DOGEUSDT", price=float("0.04846"), created_on_timeframe="5m")
    ws.drawings.add_drawing(d)
    ws.persist_drawings()
    assign_hedge_action(
        ws,
        drawing_id=d.drawing_id,
        hedge_action="hedge_close_25",
        trigger_direction="down",
        drawing_lane="live",
    )
    preview = load_preview("DOGEUSDT", sid, root=place_env["preview_root"])
    from research_charts.hlm_setup_lane_v1 import active_setup_id_for_live_lane

    live_setup_stamp = active_setup_id_for_live_lane(preview, symbol="DOGEUSDT")
    drawing = ws.drawings.get_drawing(d.drawing_id)
    meta = dict(drawing.metadata or {})
    meta["hedge_setup_id"] = live_setup_stamp
    ws.drawings.update_drawing(ws._trp["dc_replace"](drawing, metadata=meta))
    ws.persist_drawings()
    assert preview is not None
    add_preview_line_from_chart(
        preview,
        sim_drawing_id=d.drawing_id,
        hedge_action="hedge_close_25",
        trigger_price="0.04846",
        trigger_direction="down",
    )
    finalize_preview_from_session(ws, preview, {"symbol": "DOGEUSDT"}, FINALIZE_SYNC)
    save_preview(preview, root=place_env["preview_root"])
    return {"prep": prep, "drawing_id": d.drawing_id}


def _drag_close(place_env, drawing_id: str, price: str, revision: int):
    sid = place_env.get("live_setup_id") or _SID
    prev = _preview(place_env)
    line = next(r for r in prev["action_lines"] if r.get("sim_drawing_id") == drawing_id)
    return live_drag(
        place_env["ws"],
        {
            "symbol": "DOGEUSDT",
            "live_setup_id": sid,
            "sim_drawing_id": drawing_id,
            "live_line_ref": line.get("live_line_ref"),
            "hedge_action": "hedge_close_25",
            "trigger_price": price,
            "revision": revision,
        },
    )


def _preview(place_env):
    sid = place_env.get("live_setup_id") or _SID
    return load_preview("DOGEUSDT", sid, root=place_env["preview_root"])


def test_partial_tp_crossed_drag_persists_placeability_blocked(place_env, monkeypatch):
    ctx = _prepare_with_close(place_env, monkeypatch)
    prev = _preview(place_env)
    rev = int(prev["revision"])
    out = _drag_close(place_env, ctx["drawing_id"], "0.04851", rev)
    assert out["ok"] is True
    assert out.get("prepared_local_price_persistence") is True
    assert out.get("exchange_trigger_placeability", {}).get("exchange_placeable") is False
    line = out["updated_line"]
    assert line["trigger_price_exchange"] == "0.04851"
    assert line["exchange_status"] == EXECUTION_STATUS_DRAFT
    assert out["actual_exchange_writes"] == 0
    assert int(out["preview"]["revision"]) == rev + 1
    prep_row = next(
        p for p in out["preview"]["prepared_orders"] if p.get("action") == "hedge_close_25"
    )
    assert prep_row.get("exchange_placeable") is False


def test_partial_tp_at_last_price_persists(place_env, monkeypatch):
    ctx = _prepare_with_close(place_env, monkeypatch)
    prev = _preview(place_env)
    out = _drag_close(place_env, ctx["drawing_id"], "0.04850", int(prev["revision"]))
    assert out["ok"] is True
    assert out["updated_line"]["trigger_price_exchange"] in ("0.04850", "0.0485")
    assert out["exchange_trigger_placeability"]["exchange_placeable"] is False


def test_partial_tp_valid_below_last_placeable(place_env, monkeypatch):
    ctx = _prepare_with_close(place_env, monkeypatch)
    prev = _preview(place_env)
    out = _drag_close(place_env, ctx["drawing_id"], "0.04839", int(prev["revision"]))
    assert out["ok"] is True
    assert out["exchange_trigger_placeability"]["exchange_placeable"] is True


def test_non_prepared_local_still_blocks_crossed_drag(place_env, monkeypatch):
    ctx = _prepare_with_close(place_env, monkeypatch)
    monkeypatch.setattr(
        "research_charts.hlm_prepared_local_drawing_mutation_v1.prepared_local_price_persistence_eligible",
        lambda **k: (False, ["session:order_map_non_empty"]),
    )
    prev = _preview(place_env)
    out = _drag_close(place_env, ctx["drawing_id"], "0.04851", int(prev["revision"]))
    assert out["ok"] is False
    assert out.get("error") == "trigger_already_crossed"


def test_partial_tp_native_amend_preflight_still_blocks_crossed(place_env, monkeypatch):
    line = {
        "trigger_direction": "down",
        "trigger_price_exchange": "0.04851",
        "hedge_action": "hedge_close_25",
    }
    session = {
        "hedge_lifecycle_p1hfg": {"tp_state": "TP_ACTIVE", "tp_ack": True, "tp_submitted_qty": "125"},
        "order_map": {
            "ll-x": {
                "order_id": "oid-1",
                "hedge_action": "hedge_close_25",
                "confirmed_trigger_price": "0.04846",
            }
        },
    }
    monkeypatch.setenv("HLM_LIVE_PARTIAL_TP_NATIVE_AMEND", "1")
    monkeypatch.setattr(
        "research_charts.hlm_live_partial_tp_amend_preflight_v1.fetch_live_price_snapshot",
        lambda sym, **kw: LivePriceSnapshot(
            sym.upper(),
            _LAST,
            Decimal("0.04850"),
            "test",
            time.time(),
        ),
    )
    out = partial_tp_amend_preflight(
        symbol="DOGEUSDT",
        session=session,
        line=line,
        live_line_ref="ll-x",
        new_trigger_raw=Decimal("0.04851"),
        short_qty=Decimal("500"),
    )
    assert out.get("ok") is False
    assert out.get("error") == "trigger_already_crossed"


def test_stale_revision_unchanged(place_env, monkeypatch):
    ctx = _prepare_with_close(place_env, monkeypatch)
    with pytest.raises(HlmHedgeValidationError, match="stale preview revision"):
        _drag_close(place_env, ctx["drawing_id"], "0.04839", 0)


def test_serialization_busy_fails_closed(place_env, monkeypatch):
    from contextlib import contextmanager

    ctx = _prepare_with_close(place_env, monkeypatch)
    prev = _preview(place_env)

    @contextmanager
    def _busy(*_a, **_k):
        yield False

    monkeypatch.setattr("research_charts.hlm_live_worker_queue_v1.serialized_setup", _busy)
    with pytest.raises(HlmHedgeValidationError, match="serialization_busy"):
        _drag_close(place_env, ctx["drawing_id"], "0.04839", int(prev["revision"]))