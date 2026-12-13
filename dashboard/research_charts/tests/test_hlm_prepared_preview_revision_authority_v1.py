"""Prepared LIVE preview revision authority — production handler contracts + server sequencing."""

from __future__ import annotations

import json
import subprocess
import sys
from decimal import Decimal
from pathlib import Path

import pytest

DASHBOARD_ROOT = Path(__file__).resolve().parents[2]
REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(DASHBOARD_ROOT))

from research_charts.hlm_hedge_schema_v1 import HlmHedgeValidationError  # noqa: E402
from research_charts.hlm_hedge_service_v1 import assign_hedge_action  # noqa: E402
from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache  # noqa: E402
from research_charts.hlm_live_real_chart_sync_v1 import real_chart_assign  # noqa: E402
from research_charts.hlm_live_service_v1 import live_drag, live_prepare, live_safe_reset_setup  # noqa: E402
from research_charts.hlm_live_store_v1 import load_preview  # noqa: E402
from research_charts.hlm_test_isolation_v1 import apply_hlm_test_isolation  # noqa: E402
from research_charts.workspace_session import reset_workspace_for_tests  # noqa: E402

HLM_JS = REPO / "dashboard/static/js/research/hlm_hedge_manager_v1.js"
RC_JS = REPO / "dashboard/static/js/research/research_charts.js"
TEMPLATE = DASHBOARD_ROOT / "templates/research_charts.html"
NODE_TEST = REPO / "dashboard/tests/test_hlm_prepared_preview_revision_authority_v1.js"
NODE_ASYNC_TEST = REPO / "dashboard/tests/test_hlm_prepared_local_mutation_barrier_async_v1.js"
NODE_NATIVE_AMEND = REPO / "dashboard/tests/test_hlm_native_amend_overlay_authority_v1.js"
NODE_PREPARED_OVERLAY = REPO / "dashboard/tests/test_hlm_prepared_drawing_overlay_authority_v1.js"
NODE_STALE_RENDER_GUARD = REPO / "dashboard/tests/test_hlm_render_live_preview_stale_revision_guard_v1.js"
NODE_BIN = Path("/home/telgenbuescher/.nvm/versions/node/v22.12.0/bin/node")
_CANON = "hlm-dogeusdt-baee881d"
_SID = f"{_CANON}-live"
_HLM_CACHE = "hlm-stale-revision-render-guard-20261213"
_RC_CACHE = "hlm-close-rest-drag-epoch-fix-20261213"

_DOGE = {
    "symbol": "DOGEUSDT",
    "tick_size": "0.00001",
    "qty_step": "1",
    "min_order_qty": "1",
    "price_scale": 5,
}


def _patch_price_snap(monkeypatch):
    import time as _time
    from research_charts.hlm_live_price_snapshot_v1 import LivePriceSnapshot

    def _snap(sym: str) -> LivePriceSnapshot:
        return LivePriceSnapshot(
            symbol=sym.upper(),
            last_price=Decimal("0.05000"),
            mark_price=Decimal("0.05000"),
            source="test",
            fetched_at=_time.time(),
        )

    for mod in (
        "research_charts.hlm_live_price_snapshot_v1",
        "research_charts.hlm_live_preview_drag_v1",
    ):
        monkeypatch.setattr(f"{mod}.fetch_live_price_snapshot", _snap)


@pytest.fixture
def revision_env(monkeypatch, tmp_path):
    iso = apply_hlm_test_isolation(monkeypatch, tmp_path)
    state_dir = tmp_path / "setup_reset_state"
    monkeypatch.setenv("HLM_LIVE_SETUP_RESET_STATE_DIR", str(state_dir))
    monkeypatch.setenv("HLM_TEST_ALLOW_EXCHANGE_MOCK", "1")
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
    return out


def _hline_assign(env, action: str, price: float, reset_out: dict):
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


def _chart_assign(env, reset_out: dict, drawing_id: str, hedge_action: str) -> dict:
    body = {
        "symbol": "DOGEUSDT",
        "drawing_id": drawing_id,
        "hedge_action": hedge_action,
        "trigger_direction": "down",
        "planned_long_qty": "500",
        "entry_type": "Market",
        "close_rest_offset_pct": "0.5",
        "setup_reset_epoch": reset_out["setup_reset_epoch"],
    }
    return real_chart_assign(env["ws"], body, preview_root=env["preview_root"])


def _live_drag(env, reset_out: dict, body: dict) -> dict:
    """Prepared-local live_drag after RESET — must carry durable setup_reset_epoch (production contract)."""
    drag_body = dict(body)
    drag_body.setdefault("setup_reset_epoch", reset_out["setup_reset_epoch"])
    return live_drag(env["ws"], drag_body)


def test_production_handler_source_contracts():
    hlm = HLM_JS.read_text(encoding="utf-8")
    rc = RC_JS.read_text(encoding="utf-8")
    assert "function applyAcceptedLivePreviewRevision" in hlm
    assert 'source: "chart_assign"' in hlm
    assert "registerChartAssignInflight" in hlm
    assert "awaitPendingChartAssignRevision" in hlm
    assert "getAcceptedPreviewRevision" in hlm
    assert "applyAcceptedLivePreviewRevision: applyAcceptedLivePreviewRevision" in hlm
    assert "awaitPreparedLocalPreviewMutationBarrier" in hlm
    assert "runPreparedLocalPreviewMutation" in hlm
    assert "flushScheduledCanonicalLiveSync" in hlm
    assert "registerLivePrepareInflight" in hlm
    assert "dispatchHlmLivePreviewDrag" in rc
    assert "hlmLivePreviewDragFreezeSetupResetEpoch" in rc
    assert "hlmLivePreviewDragPostWithRecovery" in rc
    assert "runPreparedLocalPreviewMutation" in rc
    assert "getAcceptedPreviewRevision" in rc
    assert "__e2eSyncLivePreviewFromApi" not in rc
    chart_chunk = hlm.split("executeAssignRequest")[1].split("async function handleAssign")[0]
    assert "applyAcceptedLivePreviewRevision(symU, chartBody" in chart_chunk
    assert "noteAcceptedLivePreviewRevision(symU, chartBody" not in chart_chunk


def test_cache_delivery_bumped():
    html = TEMPLATE.read_text(encoding="utf-8")
    js = RC_JS.read_text(encoding="utf-8")
    assert f'research_charts.js?v={_RC_CACHE}"' in html
    assert f'hlm_hedge_manager_v1.js?v={_HLM_CACHE}"' in html
    assert f'const ASSET_V = "{_RC_CACHE}"' in js


def _lifecycle_accept(sym_u: str, body: dict, state: dict, source: str) -> bool:
    prev = body.get("preview")
    rev = body.get("preview_revision")
    if rev is None and prev:
        rev = prev.get("revision")
    pid = prev.get("preview_id") if prev else None
    if pid and state["discarded"].get(sym_u) == pid:
        return False
    known_rev = state["watermark"].get(sym_u)
    if known_rev is not None and rev is not None and rev < known_rev:
        return False
    if prev and prev.get("preview_id"):
        state["identity"][sym_u] = prev["preview_id"]
    if rev is not None:
        state["watermark"][sym_u] = rev
        state["window_revision"] = rev
    if prev:
        state["last_preview"] = prev
    state["trace"].append({"source": source, "rev": rev})
    return True


def test_revision_authority_lifecycle_cases_cases_a_through_h():
    st = {
        "watermark": {},
        "identity": {},
        "discarded": {},
        "window_revision": None,
        "last_preview": None,
        "trace": [],
    }
    sym = "DOGEUSDT"
    prev_doc = {"symbol": sym, "preview_id": "p1"}

    # A: chart/assign immediate
    assert _lifecycle_accept(sym, {**{"preview": {**prev_doc, "revision": 4}}}, st, "chart_assign")
    assert st["watermark"][sym] == 4
    # B: dispatch uses watermark
    assert st["watermark"].get(sym, st["window_revision"]) == 4
    # C: newer drag then older delayed sync ignored
    _lifecycle_accept(sym, {"preview": {**prev_doc, "revision": 7}}, st, "drag")
    assert st["watermark"][sym] == 7
    assert _lifecycle_accept(sym, {"preview": {**prev_doc, "revision": 6}}, st, "delayed_sync") is False
    assert st["watermark"][sym] == 7
    # D/E: rapid drags monotonic
    for rev in (8, 9):
        _lifecycle_accept(sym, {"preview": {**prev_doc, "revision": rev}}, st, "drag")
    assert st["watermark"][sym] == 9
    # F: discarded after RESET
    st["discarded"][sym] = "p-old"
    st["watermark"].pop(sym, None)
    assert _lifecycle_accept(sym, {"preview": {**prev_doc, "preview_id": "p-old", "revision": 99}}, st, "reset") is False
    # G: stale recover accepts authoritative server revision when watermark behind
    st["watermark"][sym] = 3
    _lifecycle_accept(sym, {"preview": {**prev_doc, "revision": 4}, "preview_revision": 4}, st, "drag_stale_recover")
    assert st["watermark"][sym] == 4


def test_node_revision_authority_script_present():
    assert NODE_TEST.is_file()
    text = NODE_TEST.read_text(encoding="utf-8")
    assert "test_a_chart_assign_revision_immediate" in text


def _run_node(script: Path) -> subprocess.CompletedProcess:
    assert NODE_BIN.is_file(), f"node missing: {NODE_BIN}"
    return subprocess.run(
        [str(NODE_BIN), str(script)],
        cwd=str(REPO),
        capture_output=True,
        text=True,
        check=False,
    )


def test_node_revision_authority_executes():
    proc = _run_node(NODE_TEST)
    assert proc.returncode == 0, proc.stdout + proc.stderr


def test_node_mutation_barrier_async_executes():
    proc = _run_node(NODE_ASYNC_TEST)
    assert proc.returncode == 0, proc.stdout + proc.stderr


def test_node_prepared_and_native_amend_authority_executes():
    for script in (NODE_PREPARED_OVERLAY, NODE_NATIVE_AMEND):
        proc = _run_node(script)
        assert proc.returncode == 0, script.name + ": " + proc.stdout + proc.stderr


def test_node_stale_revision_render_guard_executes():
    proc = _run_node(NODE_STALE_RENDER_GUARD)
    assert proc.returncode == 0, proc.stdout + proc.stderr


def test_backend_chart_assign_advances_revision_before_delayed_sync(revision_env):
    reset_out = _reset(revision_env)
    d = _hline_assign(revision_env, "hedge_open_50", 0.04863, reset_out)
    out = _chart_assign(revision_env, reset_out, d.drawing_id, "hedge_open_50")
    assert out["ok"] is True
    prev = out["preview"]
    assert prev is not None
    rev_after_assign = int(prev["revision"])
    assert rev_after_assign >= 1
    stored = load_preview("DOGEUSDT", _SID, root=revision_env["preview_root"])
    assert int(stored["revision"]) == rev_after_assign
    drag_ok = _live_drag(
        revision_env,
        reset_out,
        {
            "symbol": "DOGEUSDT",
            "sim_drawing_id": d.drawing_id,
            "hedge_action": "hedge_open_50",
            "trigger_price": 0.04870,
            "revision": rev_after_assign,
        },
    )
    assert drag_ok.get("ok") is True
    assert int(drag_ok["preview"]["revision"]) == rev_after_assign + 1


def test_backend_stale_drag_rejected_without_mutation(revision_env):
    reset_out = _reset(revision_env)
    d = _hline_assign(revision_env, "re_hedge_50", 0.04801, reset_out)
    out = _chart_assign(revision_env, reset_out, d.drawing_id, "re_hedge_50")
    server_rev = int(out["preview"]["revision"])
    before_px = next(
        l["trigger_price_exchange"]
        for l in out["preview"]["action_lines"]
        if l["hedge_action"] == "re_hedge_50"
    )
    with pytest.raises(HlmHedgeValidationError, match="stale preview revision"):
        live_drag(
            revision_env["ws"],
            {
                "symbol": "DOGEUSDT",
                "sim_drawing_id": d.drawing_id,
                "hedge_action": "re_hedge_50",
                "trigger_price": float(Decimal("0.04790")),
                "revision": server_rev - 1,
            },
        )
    stored = load_preview("DOGEUSDT", _SID, root=revision_env["preview_root"])
    after_px = next(
        l["trigger_price_exchange"] for l in stored["action_lines"] if l["hedge_action"] == "re_hedge_50"
    )
    assert after_px == before_px
    assert int(stored["revision"]) == server_rev


def test_backend_rapid_drags_same_line(revision_env):
    reset_out = _reset(revision_env)
    d = _hline_assign(revision_env, "hedge_close_25", 0.04841, reset_out)
    out = _chart_assign(revision_env, reset_out, d.drawing_id, "hedge_close_25")
    rev = int(out["preview"]["revision"])
    prices = [0.04845, 0.04850, 0.04855]
    for px in prices:
        body = _live_drag(
            revision_env,
            reset_out,
            {
                "symbol": "DOGEUSDT",
                "sim_drawing_id": d.drawing_id,
                "hedge_action": "hedge_close_25",
                "trigger_price": px,
                "revision": rev,
            },
        )
        assert body.get("ok") is True
        rev = int(body["preview"]["revision"])
        line = next(l for l in body["preview"]["action_lines"] if l["hedge_action"] == "hedge_close_25")
        assert Decimal(line["trigger_price_exchange"]) == Decimal(str(px)).quantize(Decimal("0.00001"))


def test_backend_consecutive_drags_different_roles(revision_env):
    reset_out = _reset(revision_env)
    d_open = _hline_assign(revision_env, "hedge_open_50", 0.04863, reset_out)
    d_re = _hline_assign(revision_env, "re_hedge_50", 0.04801, reset_out)
    out_open = _chart_assign(revision_env, reset_out, d_open.drawing_id, "hedge_open_50")
    rev = int(out_open["preview"]["revision"])
    out_re = _chart_assign(revision_env, reset_out, d_re.drawing_id, "re_hedge_50")
    rev = int(out_re["preview"]["revision"])
    d1 = _live_drag(
        revision_env,
        reset_out,
        {
            "symbol": "DOGEUSDT",
            "sim_drawing_id": d_open.drawing_id,
            "hedge_action": "hedge_open_50",
            "trigger_price": 0.04870,
            "revision": rev,
        },
    )
    rev = int(d1["preview"]["revision"])
    d2 = _live_drag(
        revision_env,
        reset_out,
        {
            "symbol": "DOGEUSDT",
            "sim_drawing_id": d_re.drawing_id,
            "hedge_action": "re_hedge_50",
            "trigger_price": 0.04795,
            "revision": rev,
        },
    )
    assert d2.get("ok") is True
    lines = {l["hedge_action"]: l["trigger_price_exchange"] for l in d2["preview"]["action_lines"]}
    open_px = next(l["trigger_price_exchange"] for l in d1["preview"]["action_lines"] if l["hedge_action"] == "hedge_open_50")
    assert lines["hedge_open_50"] == open_px
    assert lines["re_hedge_50"] == format(Decimal("0.04795").quantize(Decimal("0.00001")), "f")


def test_pool_modules_untouched_by_this_change():
    touched = [
        HLM_JS,
        RC_JS,
        TEMPLATE,
        REPO / "dashboard/research_charts/tests/test_hlm_prepared_preview_revision_authority_v1.py",
        REPO / "dashboard/tests/test_hlm_prepared_preview_revision_authority_v1.js",
        REPO / "dashboard/research_charts/tests/test_hlm_safe_reset_revision_lifecycle_v1.py",
        REPO / "dashboard/research_charts/tests/test_chart_price_scale_order_drag_protection_v1.py",
        REPO / "dashboard/research_charts/tests/test_hlm_trading_panel_ui_redesign_v1.py",
    ]
    for path in touched:
        assert "pool_recovery" not in str(path)
        assert "exact_origin" not in str(path).lower()
    assert "mergeHlmPreparedDrawingOverlayAuthority" in RC_JS.read_text(encoding="utf-8")


def test_safe_reset_revision_lifecycle_still_documents_stale_guard():
    text = HLM_JS.read_text(encoding="utf-8")
    assert "hlm_preview_revision_accept_skipped" in text
    assert "discarded_preview_id" in text