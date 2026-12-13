"""Direct Line Commit P1 — prepared-local preview JSON exclusive configured trigger authority."""

from __future__ import annotations

import json
import sys
from decimal import Decimal
from pathlib import Path

import pytest

DASHBOARD_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(DASHBOARD_ROOT))

from research_charts.hlm_hedge_schema_v1 import HlmHedgeValidationError, EXECUTION_STATUS_DRAFT  # noqa: E402
from research_charts.hlm_hedge_service_v1 import assign_hedge_action  # noqa: E402
from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache  # noqa: E402
from research_charts.hlm_live_finalize_v1 import FINALIZE_FULL, FINALIZE_SYNC, finalize_preview_from_session  # noqa: E402
from research_charts.hlm_live_preview_line_lifecycle_v1 import add_preview_line_from_chart  # noqa: E402
from research_charts.hlm_live_real_chart_sync_v1 import real_chart_assign  # noqa: E402
from research_charts.hlm_live_service_v1 import live_drag, live_get, live_prepare, live_safe_reset_setup  # noqa: E402
from research_charts.hlm_live_store_v1 import load_preview, save_preview  # noqa: E402
from research_charts.hlm_live_preview_sync_v1 import resolve_authoritative_action_line_trigger  # noqa: E402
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
_LAST = Decimal("0.04850")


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


def _patch_price_snap(monkeypatch):
    import time as _time
    from research_charts.hlm_live_price_snapshot_v1 import LivePriceSnapshot

    def _snap(sym: str, **kw):
        return LivePriceSnapshot(sym.upper(), _LAST, _LAST, "test", _time.time())

    for mod in (
        "research_charts.hlm_live_price_snapshot_v1",
        "research_charts.hlm_live_preview_drag_v1",
    ):
        monkeypatch.setattr(f"{mod}.fetch_live_price_snapshot", _snap)


@pytest.fixture
def dlc_env(monkeypatch, tmp_path):
    iso = apply_hlm_test_isolation(monkeypatch, tmp_path)
    state_dir = tmp_path / "setup_reset_state"
    monkeypatch.setenv("HLM_LIVE_SETUP_RESET_STATE_DIR", str(state_dir))
    monkeypatch.setenv("HLM_LIVE_PREVIEW_ENABLED", "1")
    monkeypatch.setenv("HLM_LIVE_READINESS_MOCK", "1")
    monkeypatch.setattr(
        "research_charts.hlm_safe_reset_setup_v1.assess_safe_reset_flat_gate",
        lambda **k: {
            "ok": True,
            "blockers": [],
            "long_size": "0",
            "short_size": "0",
            "open_orders_count": 0,
            "actual_exchange_writes": 0,
        },
    )
    monkeypatch.setattr(
        "research_charts.hlm_safe_reset_setup_v1._archive_dir",
        lambda: tmp_path / "arch",
    )
    (iso["sim"] / "hlm_symbol_setups.json").write_text(json.dumps({"DOGEUSDT": _CANON}), encoding="utf-8")
    clear_instrument_cache_for_tests()
    prime_instrument_cache("DOGEUSDT", _DOGE)
    ws = reset_workspace_for_tests()
    monkeypatch.setattr(
        ws,
        "snapshot",
        lambda: {"drawings_version": 0, "hlm": {"symbol": "DOGEUSDT", "lines": []}},
    )
    _patch_price_snap(monkeypatch)
    _mock_flat_session(monkeypatch)
    return {"ws": ws, "preview_root": iso["preview"], "state_dir": state_dir}


def _reset(env) -> dict:
    out = live_safe_reset_setup(
        env["ws"],
        {
            "symbol": "DOGEUSDT",
            "confirm": True,
            "planned_long_qty": "500",
            "entry_type": "Market",
            "close_rest_offset_pct": "0.5",
        },
    )
    assert out["ok"] is True
    env["reset"] = out
    env["sid"] = str(out["live_setup_id"])
    return out


def _hline(env, action: str, price: float, reset_out: dict):
    ws = env["ws"]
    d = ws._trp["make_hline"](symbol="DOGEUSDT", price=float(price), created_on_timeframe="5m")
    ws.drawings.add_drawing(d)
    ws.persist_drawings()
    assign_hedge_action(
        ws,
        drawing_id=d.drawing_id,
        hedge_action=action,
        trigger_direction="down",
        drawing_lane="live",
        assign_body={"setup_reset_epoch": reset_out["setup_reset_epoch"]},
    )
    ws.persist_drawings()
    return d


def _bind_line(env, reset_out: dict, drawing_id: str, action: str, price: str) -> dict:
    return real_chart_assign(
        env["ws"],
        {
            "symbol": "DOGEUSDT",
            "drawing_id": drawing_id,
            "hedge_action": action,
            "trigger_direction": "down",
            "planned_long_qty": "500",
            "entry_type": "Market",
            "close_rest_offset_pct": "0.5",
            "setup_reset_epoch": reset_out["setup_reset_epoch"],
        },
        preview_root=env["preview_root"],
    )


def _set_chart_price(env, drawing_id: str, price: float) -> None:
    ws = env["ws"]
    drawing = ws.drawings.get_drawing(drawing_id)
    ws.drawings.update_drawing(ws._trp["dc_replace"](drawing, price=float(price)))
    ws.persist_drawings()


def _line_px(preview: dict, action: str) -> Decimal:
    raw = next(
        r["trigger_price_exchange"]
        for r in preview.get("action_lines") or []
        if r.get("hedge_action") == action
    )
    return Decimal(str(raw))


def _drag(env, line: dict, price: str, revision: int) -> dict:
    sid = env["sid"]
    body = {
        "symbol": "DOGEUSDT",
        "live_setup_id": sid,
        "sim_drawing_id": line["sim_drawing_id"],
        "live_line_ref": line.get("live_line_ref"),
        "hedge_action": line["hedge_action"],
        "trigger_price": price,
        "revision": revision,
    }
    reset = env.get("reset") or {}
    if reset.get("setup_reset_epoch"):
        body["setup_reset_epoch"] = reset["setup_reset_epoch"]
    return live_drag(env["ws"], body)


def _triple_line_env(env) -> dict:
    reset_out = _reset(env)
    sid = reset_out["live_setup_id"]
    env["sid"] = sid
    env.setdefault("reset", reset_out)
    d_open = _hline(env, "hedge_open_50", 0.04863, reset_out)
    d_close = _hline(env, "hedge_close_25", 0.04846, reset_out)
    d_re = _hline(env, "re_hedge_50", 0.04710, reset_out)
    for d, action in (
        (d_open, "hedge_open_50"),
        (d_close, "hedge_close_25"),
        (d_re, "re_hedge_50"),
    ):
        _bind_line(env, reset_out, d.drawing_id, action, "0")
    preview = load_preview("DOGEUSDT", sid, root=env["preview_root"])
    assert preview is not None
    # Commit authoritative re-hedge while chart still shows stale 0.04710.
    re_line = next(r for r in preview["action_lines"] if r["hedge_action"] == "re_hedge_50")
    out = _drag(env, re_line, "0.04729", int(preview["revision"]))
    assert out["ok"] is True
    _set_chart_price(env, d_re.drawing_id, 0.04710)
    return {
        "preview": load_preview("DOGEUSDT", sid, root=env["preview_root"]),
        "drawings": {"open": d_open.drawing_id, "close": d_close.drawing_id, "re": d_re.drawing_id},
        "reset": reset_out,
    }


def test_a_rehedge_commit_survives_stale_chart_after_sync_paths(dlc_env):
    ctx = _triple_line_env(dlc_env)
    preview = ctx["preview"]
    assert _line_px(preview, "re_hedge_50") == Decimal("0.04729")
    ws = dlc_env["ws"]
    for mode in (FINALIZE_SYNC, FINALIZE_FULL):
        p = load_preview("DOGEUSDT", dlc_env["sid"], root=dlc_env["preview_root"])
        finalize_preview_from_session(ws, p, {"symbol": "DOGEUSDT"}, mode)
        save_preview(p, root=dlc_env["preview_root"])
        assert _line_px(p, "re_hedge_50") == Decimal("0.04729")
    live_prepare(ws, {"symbol": "DOGEUSDT", "planned_long_qty": "500", "entry_type": "Market"})
    live_get(
        {"symbol": "DOGEUSDT", "live_setup_id": dlc_env["sid"], "finalize": "sync"},
        session=ws,
    )
    p2 = load_preview("DOGEUSDT", dlc_env["sid"], root=dlc_env["preview_root"])
    assert _line_px(p2, "re_hedge_50") == Decimal("0.04729")


def test_b_partial_tp_commit_leaves_siblings_unchanged(dlc_env):
    ctx = _triple_line_env(dlc_env)
    preview = ctx["preview"]
    open_px = _line_px(preview, "hedge_open_50")
    re_px = _line_px(preview, "re_hedge_50")
    close_line = next(r for r in preview["action_lines"] if r["hedge_action"] == "hedge_close_25")
    out = _drag(dlc_env, close_line, "0.04840", int(preview["revision"]))
    assert out["ok"] is True
    p = load_preview("DOGEUSDT", dlc_env["sid"], root=dlc_env["preview_root"])
    assert _line_px(p, "hedge_close_25") == Decimal("0.04840")
    assert _line_px(p, "hedge_open_50") == open_px
    assert _line_px(p, "re_hedge_50") == re_px


def test_c_prepare_sync_get_full_with_stale_workspace(dlc_env):
    ctx = _triple_line_env(dlc_env)
    for did in ctx["drawings"].values():
        _set_chart_price(dlc_env, did, 0.04700)
    ws = dlc_env["ws"]
    live_prepare(ws, {"symbol": "DOGEUSDT", "planned_long_qty": "500", "entry_type": "Market"})
    p = load_preview("DOGEUSDT", dlc_env["sid"], root=dlc_env["preview_root"])
    finalize_preview_from_session(ws, p, {"symbol": "DOGEUSDT"}, FINALIZE_SYNC)
    save_preview(p, root=dlc_env["preview_root"])
    live_get({"symbol": "DOGEUSDT", "live_setup_id": dlc_env["sid"], "finalize": "full"}, session=ws)
    p2 = load_preview("DOGEUSDT", dlc_env["sid"], root=dlc_env["preview_root"])
    assert _line_px(p2, "re_hedge_50") == Decimal("0.04729")
    assert _line_px(p2, "hedge_open_50") != Decimal("0.04700")


def test_d_new_line_assign_preserves_existing_prices(dlc_env):
    ctx = _triple_line_env(dlc_env)
    before = {r["hedge_action"]: r["trigger_price_exchange"] for r in ctx["preview"]["action_lines"]}
    reset_out = ctx["reset"]
    d_new = _hline(dlc_env, "hedge_close_25", 0.04820, reset_out)
    _bind_line(dlc_env, reset_out, d_new.drawing_id, "hedge_close_25", "0")
    p = load_preview("DOGEUSDT", dlc_env["sid"], root=dlc_env["preview_root"])
    for action, px in before.items():
        assert _line_px(p, action) == Decimal(str(px))


def test_e_reload_persisted_preview_exact_prices(dlc_env):
    _triple_line_env(dlc_env)
    from research_charts.hlm_live_store_v1 import preview_path

    sid = dlc_env["sid"]
    disk = json.loads(preview_path("DOGEUSDT", sid, root=dlc_env["preview_root"]).read_text(encoding="utf-8"))
    assert _line_px(disk, "re_hedge_50") == Decimal("0.04729")


def test_f_stale_revision_rejected(dlc_env):
    ctx = _triple_line_env(dlc_env)
    preview = ctx["preview"]
    line = next(r for r in preview["action_lines"] if r["hedge_action"] == "re_hedge_50")
    with pytest.raises(HlmHedgeValidationError, match="stale preview revision"):
        _drag(dlc_env, line, "0.04735", 0)


def test_f_stale_setup_reset_epoch_on_assign(dlc_env):
    ctx = _triple_line_env(dlc_env)
    reset_out = ctx["reset"]
    d_new = _hline(dlc_env, "hedge_open_50", 0.04900, reset_out)
    with pytest.raises(HlmHedgeValidationError, match="stale setup_reset_epoch"):
        real_chart_assign(
            dlc_env["ws"],
            {
                "symbol": "DOGEUSDT",
                "drawing_id": d_new.drawing_id,
                "hedge_action": "hedge_open_50",
                "trigger_direction": "down",
                "planned_long_qty": "500",
                "entry_type": "Market",
                "setup_reset_epoch": "stale-epoch",
            },
            preview_root=dlc_env["preview_root"],
        )


def test_g_duplicate_revision_cannot_overwrite_newer_commit(dlc_env):
    ctx = _triple_line_env(dlc_env)
    preview = ctx["preview"]
    line = next(r for r in preview["action_lines"] if r["hedge_action"] == "re_hedge_50")
    rev0 = int(preview["revision"])
    out1 = _drag(dlc_env, line, "0.04735", rev0)
    assert out1["ok"] is True
    with pytest.raises(HlmHedgeValidationError, match="stale preview revision"):
        _drag(dlc_env, line, "0.04720", rev0)


def test_h_start_resolution_prefers_committed_preview_over_stale_chart(dlc_env):
    ctx = _triple_line_env(dlc_env)
    preview = load_preview("DOGEUSDT", dlc_env["sid"], root=dlc_env["preview_root"])
    line = next(r for r in preview["action_lines"] if r["hedge_action"] == "re_hedge_50")
    auth = resolve_authoritative_action_line_trigger(
        dlc_env["ws"], symbol="DOGEUSDT", line=line, preview=preview
    )
    assert auth["trigger_price_exchange"] == "0.04729"
    assert auth.get("source") == "preview_configured_authority"


def test_i_persist_without_chart_projection_or_readiness(dlc_env, monkeypatch):
    ctx = _triple_line_env(dlc_env)
    preview = ctx["preview"]
    line = next(r for r in preview["action_lines"] if r["hedge_action"] == "hedge_close_25")

    def _boom(*a, **k):
        raise RuntimeError("chart_projection_blocked")

    monkeypatch.setattr(
        "research_charts.hlm_live_preview_sync_v1.sync_chart_hedge_hline_price",
        _boom,
    )
    out = _drag(dlc_env, line, "0.04841", int(preview["revision"]))
    assert out["ok"] is True
    assert out.get("prepared_local_price_persistence") is True
    disk = load_preview("DOGEUSDT", dlc_env["sid"], root=dlc_env["preview_root"])
    assert _line_px(disk, "hedge_close_25") == Decimal("0.04841")


def test_j_crossed_trigger_persist_and_strict_placeability(dlc_env, monkeypatch):
    ctx = _triple_line_env(dlc_env)
    preview = ctx["preview"]
    line = next(r for r in preview["action_lines"] if r["hedge_action"] == "hedge_close_25")
    out = _drag(dlc_env, line, "0.04851", int(preview["revision"]))
    assert out["ok"] is True
    assert out["exchange_trigger_placeability"]["exchange_placeable"] is False
    assert out["updated_line"]["exchange_status"] == EXECUTION_STATUS_DRAFT
    monkeypatch.setattr(
        "research_charts.hlm_prepared_local_drawing_mutation_v1.prepared_local_price_persistence_eligible",
        lambda **k: (False, ["blocked"]),
    )
    prev2 = load_preview("DOGEUSDT", dlc_env["sid"], root=dlc_env["preview_root"])
    line2 = next(r for r in prev2["action_lines"] if r["hedge_action"] == "hedge_close_25")
    blocked = _drag(dlc_env, line2, "0.04852", int(prev2["revision"]))
    assert blocked.get("ok") is False
    assert blocked.get("error") == "trigger_already_crossed"