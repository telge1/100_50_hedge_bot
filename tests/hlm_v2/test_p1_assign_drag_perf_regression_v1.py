"""P1 assign/drag FULL dedup — metrics, chains, exchange_followup contract."""

from __future__ import annotations

import pytest

pytest.skip(
    "HLM_V2_CHART_BASELINE_RESTORE_DEC16_DEACTIVATED: P1 client/server assign-drag dedup unloaded from chart baseline",
    allow_module_level=True,
)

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
    effective_disarmed_for_preview_geometry,
)
from research_charts.hlm_live_service_v1 import (  # noqa: E402
    live_drag,
    live_get,
    live_preview_sync,
    live_real_chart_assign,
    live_validate,
)
from research_charts.hlm_live_finalize_v1 import FINALIZE_FULL, FINALIZE_SYNC, finalize_preview_from_session  # noqa: E402
from research_charts.workspace_session import reset_workspace_for_tests  # noqa: E402

_SYM = "DOGEUSDT"
_DOGE = {
    "symbol": _SYM,
    "tick_size": "0.00001",
    "qty_step": "1",
    "min_order_qty": "1",
    "price_scale": 5,
}


class ChainMetrics:
    def __init__(self) -> None:
        self.full_finalize = 0
        self.bundle_fetch = 0
        self.transport_calls = 0
        self.preview_saves = 0
        self.sync_now = 0


def _install_metrics(monkeypatch, metrics: ChainMetrics) -> None:
    from research_charts.hlm_live_readiness_v1 import refresh_preview_exchange_state as _real_refresh

    _real_finalize = finalize_preview_from_session

    def _counting_finalize(*args, **kwargs):
        mode = kwargs.get("mode")
        if mode is None and len(args) >= 4:
            mode = args[3]
        if mode == FINALIZE_FULL:
            metrics.full_finalize += 1
        return _real_finalize(*args, **kwargs)

    def _counting_refresh(*args, **kwargs):
        metrics.full_finalize += 1
        return _real_refresh(*args, **kwargs)

    def _bundle(symbol: str, **kwargs):
        metrics.bundle_fetch += 1
        metrics.transport_calls += 1
        return {
            "symbol": symbol.upper(),
            "positions": {"ok": True, "long": [], "short": []},
            "open_orders": {"ok": True, "orders": []},
            "wallet": {"ok": True, "result": {"list": [{"totalAvailableBalance": "1000"}]}},
            "instrument_meta": _DOGE,
            "reference_price": Decimal("0.05"),
            "read_error": None,
        }

    from research_charts.hlm_live_store_v1 import save_preview as _real_save

    def _counting_save(preview, **kwargs):
        metrics.preview_saves += 1
        return _real_save(preview, **kwargs)

    import research_charts.hlm_live_sync_coordinator_v1 as sync_mod

    _orig_sync_now = sync_mod.run_full_validate_now

    def _counting_sync_now(*args, **kwargs):
        metrics.sync_now += 1
        return _orig_sync_now(*args, **kwargs)

    monkeypatch.setattr("research_charts.hlm_live_finalize_v1.finalize_preview_from_session", _counting_finalize)
    monkeypatch.setattr("research_charts.hlm_live_sync_coordinator_v1.finalize_preview_from_session", _counting_finalize)
    monkeypatch.setattr("research_charts.hlm_live_readiness_v1.refresh_preview_exchange_state", _counting_refresh)
    monkeypatch.setattr("research_charts.hlm_live_exchange_bundle_v1.fetch_exchange_bundle", _bundle)
    monkeypatch.setattr(sync_mod, "run_full_validate_now", _counting_sync_now)
    monkeypatch.setattr("research_charts.hlm_live_store_v1.save_preview", _counting_save)
    monkeypatch.setattr("research_charts.hlm_live_preview_drag_v1.save_preview", _counting_save)
    monkeypatch.setattr(
        "research_charts.hlm_live_preview_drag_v1.trigger_block_for_last_price",
        lambda **kwargs: None,
    )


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

    from research_charts.hlm_live_price_snapshot_v1 import LivePriceSnapshot

    def _price_snap(sym: str) -> LivePriceSnapshot:
        return LivePriceSnapshot(
            symbol=sym.upper(),
            last_price=Decimal("0.05"),
            mark_price=Decimal("0.05"),
            source="test",
            fetched_at=time.time(),
        )

    for mod in (
        "research_charts.hlm_live_price_snapshot_v1",
        "research_charts.hlm_live_preview_drag_v1",
    ):
        monkeypatch.setattr(f"{mod}.fetch_live_price_snapshot", _price_snap)

    def _preview_root():
        return preview

    monkeypatch.setattr("research_charts.hlm_live_store_v1.resolve_live_preview_dir", _preview_root)
    monkeypatch.setattr("research_charts.hlm_live_service_v1.preview_root", _preview_root)
    monkeypatch.setattr("research_charts.hlm_live_sync_coordinator_v1.preview_root", _preview_root)

    ws = reset_workspace_for_tests()
    metrics = ChainMetrics()
    _install_metrics(monkeypatch, metrics)
    return {"ws": ws, "preview_root": preview, "metrics": metrics}


def _reset_exchange_sync_coordinator() -> None:
    import research_charts.hlm_live_sync_coordinator_v1 as sync_mod

    with sync_mod._lock:
        for timer in sync_mod._timers.values():
            timer.cancel()
        sync_mod._timers.clear()
        sync_mod._slots.clear()


def _wait_exchange_sync_terminal(sym: str, *, timeout_sec: float = 8.0) -> dict:
    import research_charts.hlm_live_sync_coordinator_v1 as sync_mod

    deadline = time.time() + timeout_sec
    last: dict = {}
    while time.time() < deadline:
        last = sync_mod.exchange_sync_status(sym)
        if last.get("status") in ("ok", "error"):
            return last
        time.sleep(0.1)
    return last


def _chart_assign_body(drawing_id: str, live_setup_id: str, **extra) -> dict:
    body = {
        "symbol": _SYM,
        "drawing_id": drawing_id,
        "hedge_action": "hedge_close_25",
        "trigger_direction": "up",
        "live_setup_id": live_setup_id,
    }
    body.update(extra)
    return body


def _line_bootstrap(ws, *, primary_side: str = "long", chart_assign: bool = False):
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
    drawing = ws.drawings.get_drawing(d.drawing_id)
    meta = dict(drawing.metadata or {})
    meta["hedge_setup_id"] = sid
    ws.drawings.update_drawing(ws._trp["dc_replace"](drawing, metadata=meta))
    ws.persist_drawings()
    if chart_assign:
        live_real_chart_assign(ws, _chart_assign_body(d.drawing_id, sid))
        time.sleep(1.0)
    return d.drawing_id, sid


def chain_076e66cf_after_chart_assign(ws, drawing_id: str) -> ChainMetrics:
    """Regression client chain after successful chart assign (prepare + sync)."""
    from research_charts.hlm_live_service_v1 import live_prepare

    live_prepare(ws, {"symbol": _SYM, "planned_long_qty": "400"})
    live_preview_sync({"symbol": _SYM}, session=ws)
    live_get({"symbol": _SYM, "finalize": "light"}, session=ws)
    return ChainMetrics()


def run_p1_chart_assign_success_chain(ws, drawing_id: str, live_setup_id: str, metrics: ChainMetrics) -> None:
    live_real_chart_assign(ws, _chart_assign_body(drawing_id, live_setup_id))
    live_get({"symbol": _SYM, "finalize": "light"}, session=ws)
    time.sleep(1.0)


@pytest.mark.parametrize("primary_side", ["long", "short"])
def test_assign_metrics_baseline_vs_candidate(p1_env, primary_side):
    ws = p1_env["ws"]
    drawing_id, sid = _line_bootstrap(ws, primary_side=primary_side)
    m = p1_env["metrics"]

    m.full_finalize = m.bundle_fetch = m.transport_calls = m.preview_saves = m.sync_now = 0
    from research_charts.hlm_live_service_v1 import live_prepare

    live_prepare(ws, {"symbol": _SYM, "planned_long_qty": "400", "primary_side": primary_side})
    live_preview_sync({"symbol": _SYM}, session=ws)
    baseline_full = m.full_finalize
    baseline_sync = m.sync_now
    baseline_bundle = m.bundle_fetch

    m.full_finalize = m.sync_now = m.bundle_fetch = m.transport_calls = 0
    _reset_exchange_sync_coordinator()
    run_p1_chart_assign_success_chain(ws, drawing_id, sid, m)
    slot = _wait_exchange_sync_terminal(_SYM)
    candidate_full = m.full_finalize
    candidate_sync = m.sync_now
    candidate_bundle = m.bundle_fetch

    assert baseline_sync >= 1
    assert baseline_full >= 1
    assert candidate_sync == 0
    assert slot.get("status") == "ok", slot
    assert slot.get("reason") == "chart_assign", slot
    assert candidate_full >= 1, (
        f"expected scheduled background FULL, got full={candidate_full} bundle={candidate_bundle} slot={slot}"
    )
    assert candidate_full <= baseline_full
    assert candidate_bundle <= baseline_bundle


def test_disarmed_drag_light_followup_and_zero_extra_full(p1_env):
    from research_charts.hlm_live_sync_coordinator_v1 import exchange_sync_status

    ws = p1_env["ws"]
    drawing_id, sid = _line_bootstrap(ws, primary_side="long", chart_assign=True)
    slot = _wait_exchange_sync_terminal(_SYM)
    assert slot.get("status") == "ok", slot
    m = p1_env["metrics"]
    m.full_finalize = m.sync_now = m.bundle_fetch = m.transport_calls = 0

    from research_charts.hlm_live_store_v1 import load_preview, resolve_live_preview_dir

    preview = load_preview(_SYM, sid, root=resolve_live_preview_dir())
    assert preview is not None
    assert effective_disarmed_for_preview_geometry(sym=_SYM, sid=sid, preview=preview)

    out = live_drag(
        ws,
        {
            "symbol": _SYM,
            "live_setup_id": sid,
            "sim_drawing_id": drawing_id,
            "trigger_price": "0.04340",
        },
    )
    assert out.get("ok") is True
    assert out.get("exchange_followup") == EXCHANGE_FOLLOWUP_LIGHT_REFRESH, out.get("validation")
    assert m.sync_now == 0
    assert m.full_finalize == 0
    assert m.bundle_fetch == 0
    assert out["updated_line"]["trigger_price_exchange"] == "0.04340"
    assert m.preview_saves >= 1


def test_assess_drag_exchange_followup_coordinator_error(p1_env, monkeypatch):
    ws = p1_env["ws"]
    _, sid = _line_bootstrap(ws, chart_assign=True)
    from research_charts.hlm_live_store_v1 import load_preview, resolve_live_preview_dir

    preview = load_preview(_SYM, sid, root=resolve_live_preview_dir())
    assert preview is not None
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
    _line_bootstrap(ws)
    p1_env["metrics"].sync_now = 0
    live_preview_sync({"symbol": _SYM}, session=ws)
    assert p1_env["metrics"].sync_now == 1
    assert p1_env["metrics"].full_finalize >= 1


def test_manual_live_validate_endpoint_runs(p1_env):
    ws = p1_env["ws"]
    _drawing_id, sid = _line_bootstrap(ws)
    out = live_validate({"symbol": _SYM, "live_setup_id": sid}, session=ws)
    assert out.get("ok") is True
    assert out.get("preview") is not None


def test_chart_assign_includes_exchange_sync(p1_env):
    ws = p1_env["ws"]
    drawing_id, sid = _line_bootstrap(ws)
    out = live_real_chart_assign(ws, _chart_assign_body(drawing_id, sid, trigger_direction="down"))
    assert "exchange_sync" in out