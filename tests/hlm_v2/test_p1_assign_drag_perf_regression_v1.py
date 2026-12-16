"""P1 assign/drag FULL dedup — backend chains + exchange_followup contract."""

from __future__ import annotations

import sys
import time
from decimal import Decimal
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
DASHBOARD_ROOT = ROOT / "dashboard"
sys.path.insert(0, str(DASHBOARD_ROOT))

from research_charts.hlm_hedge_service_v1 import assign_hedge_action  # noqa: E402
from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache  # noqa: E402
from research_charts.hlm_live_preview_drag_v1 import (  # noqa: E402
    EXCHANGE_FOLLOWUP_CANONICAL_FULL,
    EXCHANGE_FOLLOWUP_LIGHT_REFRESH,
    assess_drag_exchange_followup,
)
from research_charts.hlm_live_service_v1 import (  # noqa: E402
    live_drag,
    live_get,
    live_preview_sync,
    live_real_chart_assign,
    live_validate,
)
from research_charts.hlm_live_finalize_v1 import FINALIZE_FULL, FINALIZE_SYNC  # noqa: E402
from research_charts.workspace_session import reset_workspace_for_tests  # noqa: E402

_SYM = "DOGEUSDT"
_DOGE = {
    "symbol": _SYM,
    "tick_size": "0.00001",
    "qty_step": "1",
    "min_order_qty": "1",
    "price_scale": 5,
}


@pytest.fixture
def p1_env(monkeypatch, tmp_path):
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
    monkeypatch.setenv("HLM_TEST_ISOLATION_ACTIVE", "1")
    monkeypatch.setattr(ws_mod, "USER_DATA_DIR", ud)
    monkeypatch.setattr(ws_mod, "DRAWINGS_PATH", ud / "drawings.json")
    monkeypatch.setattr(ws_mod, "SETTINGS_PATH", ud / "indicator_settings.json")
    monkeypatch.setattr(reg_mod, "_registry_path", lambda: ud / "hlm_symbol_setups.json")
    lab_mod._LAB_DIR_FN = lambda: ud / "sim_lab"
    clear_instrument_cache_for_tests()
    prime_instrument_cache(_SYM, _DOGE)

    def _preview_root():
        return preview

    monkeypatch.setattr("research_charts.hlm_live_store_v1.resolve_live_preview_dir", _preview_root)
    monkeypatch.setattr("research_charts.hlm_live_sync_coordinator_v1.preview_root", _preview_root)

    ws = reset_workspace_for_tests()
    metrics = {"sync_now": 0, "bundle": 0}

    def _bundle(symbol: str, **kwargs):
        metrics["bundle"] += 1
        return {
            "symbol": symbol.upper(),
            "positions": {"ok": True, "long": [], "short": []},
            "open_orders": {"ok": True, "orders": []},
            "wallet": {"ok": True, "result": {"list": [{"totalAvailableBalance": "1000"}]}},
            "instrument_meta": _DOGE,
            "reference_price": Decimal("0.05"),
            "read_error": None,
        }

    monkeypatch.setattr("research_charts.hlm_live_exchange_bundle_v1.fetch_exchange_bundle", _bundle)

    import research_charts.hlm_live_sync_coordinator_v1 as sync_mod

    _orig_sync_now = sync_mod.run_full_validate_now

    def _counting_sync_now(*args, **kwargs):
        metrics["sync_now"] += 1
        return _orig_sync_now(*args, **kwargs)

    monkeypatch.setattr(sync_mod, "run_full_validate_now", _counting_sync_now)
    monkeypatch.setattr(
        "research_charts.hlm_live_preview_drag_v1.trigger_block_for_last_price",
        lambda **kwargs: None,
    )

    return {"ws": ws, "preview_root": preview, "metrics": metrics}


def _line_bootstrap(ws, *, primary_side: str = "long"):
    from research_charts.hlm_live_service_v1 import live_prepare

    prep = live_prepare(ws, {"symbol": _SYM, "planned_long_qty": "400", "primary_side": primary_side})
    sid = prep["preview"]["live_setup_id"]
    d = ws._trp["make_hline"](symbol=_SYM, price=float("0.04331"), created_on_timeframe="5m")
    ws.drawings.add_drawing(d)
    assign_hedge_action(
        ws,
        drawing_id=d.drawing_id,
        hedge_action="hedge_close_25",
        trigger_direction="up",
        drawing_lane="live",
    )
    ws.persist_drawings()
    live_real_chart_assign(
        ws,
        {
            "symbol": _SYM,
            "drawing_id": d.drawing_id,
            "hedge_action": "hedge_close_25",
            "trigger_direction": "up",
        },
    )
    time.sleep(0.05)
    return d.drawing_id, sid


def chain_076e66cf_assign(ws, drawing_id: str):
    live_get({"symbol": _SYM, "finalize": "light"}, session=ws)
    from research_charts.hlm_live_service_v1 import live_prepare

    live_prepare(ws, {"symbol": _SYM, "planned_long_qty": "400"})
    live_preview_sync({"symbol": _SYM}, session=ws)


def chain_p1_assign(ws, drawing_id: str):
    live_get({"symbol": _SYM, "finalize": "light"}, session=ws)
    time.sleep(0.55)


@pytest.mark.parametrize("primary_side", ["long", "short"])
def test_assign_p1_client_sync_removed_from_chain(p1_env, primary_side):
    ws = p1_env["ws"]
    drawing_id, _sid = _line_bootstrap(ws, primary_side=primary_side)
    p1_env["metrics"]["sync_now"] = 0
    chain_076e66cf_assign(ws, drawing_id)
    assert p1_env["metrics"]["sync_now"] == 1

    p1_env["metrics"]["sync_now"] = 0
    chain_p1_assign(ws, drawing_id)
    assert p1_env["metrics"]["sync_now"] == 0


def test_disarmed_drag_light_followup_and_zero_extra_sync(p1_env):
    ws = p1_env["ws"]
    drawing_id, sid = _line_bootstrap(ws)
    p1_env["metrics"]["sync_now"] = 0
    p1_env["metrics"]["bundle"] = 0
    out = live_drag(
        ws,
        {"symbol": _SYM, "sim_drawing_id": drawing_id, "trigger_price": "0.04340"},
    )
    assert out.get("ok") is True
    assert out.get("exchange_followup") == EXCHANGE_FOLLOWUP_LIGHT_REFRESH
    assert p1_env["metrics"]["sync_now"] == 0
    assert p1_env["metrics"]["bundle"] == 0
    assert out["updated_line"]["trigger_price_exchange"] == "0.04340"


def test_assess_drag_exchange_followup_coordinator_error(p1_env, monkeypatch):
    ws = p1_env["ws"]
    _, sid = _line_bootstrap(ws)
    from research_charts.hlm_live_store_v1 import load_preview, resolve_live_preview_dir

    preview = load_preview(_SYM, sid, root=resolve_live_preview_dir())
    preview["sync_state"] = {"status": "SYNCED", "reasons": []}
    monkeypatch.setattr(
        "research_charts.hlm_live_sync_coordinator_v1.exchange_sync_status",
        lambda _s: {"status": "error", "last_error": "read_failed"},
    )
    followup = assess_drag_exchange_followup(
        preview=preview,
        session=ws,
        sym=_SYM,
        sid=sid,
        finalize_mode=FINALIZE_SYNC,
        target_kind="action_line",
        presubmit_serialized=False,
    )
    assert followup == EXCHANGE_FOLLOWUP_CANONICAL_FULL


def test_explicit_preview_sync_still_full(p1_env):
    ws = p1_env["ws"]
    drawing_id, _sid = _line_bootstrap(ws)
    p1_env["metrics"]["sync_now"] = 0
    live_preview_sync({"symbol": _SYM}, session=ws)
    assert p1_env["metrics"]["sync_now"] == 1


def test_manual_live_validate_endpoint_runs(p1_env):
    ws = p1_env["ws"]
    _line_bootstrap(ws)
    out = live_validate({"symbol": _SYM}, session=ws)
    assert out.get("ok") is True
    assert out.get("preview") is not None


def test_chart_assign_includes_exchange_sync(p1_env):
    ws = p1_env["ws"]
    drawing_id, _sid = _line_bootstrap(ws)
    out = live_real_chart_assign(
        ws,
        {"symbol": _SYM, "drawing_id": drawing_id, "hedge_action": "hedge_close_25"},
    )
    assert "exchange_sync" in out