#!/usr/bin/env python3
"""HLM P5 — isolated harness for production chart failure reproduction (fake exchange only)."""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from typing import Any

_DASHBOARD_ROOT = Path(__file__).resolve().parents[2]
_REPO_ROOT = _DASHBOARD_ROOT.parent
_CODE_ROOT = Path(os.environ.get("HLM_P5_CODE_ROOT", str(_REPO_ROOT))).resolve()
_DASHBOARD_STATIC = _CODE_ROOT / "dashboard"
if not (_DASHBOARD_STATIC / "static").is_dir():
    _DASHBOARD_STATIC = _DASHBOARD_ROOT
_DASHBOARD_CODE = _CODE_ROOT / "dashboard"
_SCRIPTS = Path(__file__).resolve().parent
for p in (_CODE_ROOT, _DASHBOARD_CODE, _REPO_ROOT, _DASHBOARD_ROOT, _SCRIPTS):
    if p.is_dir() and str(p) not in sys.path:
        sys.path.insert(0, str(p))

from hlm_p1hegb_browser_e2e_harness_v1 import _DOGE, _configure_env  # noqa: E402
from hlm_p5_fake_exchange_v1 import P5IncidentFakeOM, install_p5_fake_exchange  # noqa: E402

P5_SETUP = "hlm-dogeusdt-p5-incident-e2e"
SYMBOL = "DOGEUSDT"


def _patch_p6b_market_fixtures() -> None:
    """Deterministic candle/symbol data for original research_charts.html (no ClickHouse)."""
    from research_charts.demo import demo_candles, demo_symbols

    import research_charts.service as svc

    def _p6b_incident_candles(tf: str, *, limit: int = 240) -> list[dict[str, Any]]:
        import math

        step = {"1m": 60, "5m": 300, "15m": 900, "30m": 1800, "1h": 3600, "4h": 14400}.get(tf, 300)
        n = max(60, min(limit, 500))
        end = int(_time.time()) // step * step
        mid = 0.0493
        out: list[dict[str, Any]] = []
        for i in range(n):
            t = end - (n - 1 - i) * step
            p = mid + math.sin(i / 15.0) * 0.0008
            out.append(
                {
                    "time": int(t),
                    "open": round(p - 0.0003, 6),
                    "high": round(p + 0.002, 6),
                    "low": round(p - 0.002, 6),
                    "close": round(p, 6),
                    "volume": 1200.0 + (i % 11) * 10,
                }
            )
        return out

    def _e2e_load_candles(
        symbol: str,
        timeframe: str,
        start: int | None = None,
        end: int | None = None,
        limit: int | None = None,
        **_kwargs: Any,
    ) -> dict[str, Any]:
        lim = max(60, min(int(limit or 240), 500))
        tf = str(timeframe or "5m")
        candles = _p6b_incident_candles(tf, limit=lim)
        return {
            "symbol": str(symbol).upper(),
            "timeframe": tf,
            "source": "p6b_e2e_fixture",
            "aggregation": "none" if tf == "1m" else "trp_aggregate_strict",
            "strict_complete_buckets": tf != "1m",
            "feed_ready": True,
            "candles": candles,
            "from": start,
            "to": end,
            "limit": lim,
            "cache": "miss",
            "candles_returned": len(candles),
            "timings_ms": {"total": 0},
        }

    import time as _time
    from types import SimpleNamespace

    def _list_symbol_meta() -> list[dict[str, Any]]:
        now = int(_time.time())
        return [
            {
                "symbol": str(row["symbol"]).upper(),
                "first_time": now - 86400 * 90,
                "last_time": now - 120,
                "first_time_iso": "2026-06-01T00:00:00Z",
                "last_time_iso": "2026-12-08T20:00:00Z",
                "candle_count": 120000,
                "timeframe": "1m",
                "exchange": "e2e",
                "source": "p6b_e2e_fixture",
                "timeframes": list(row.get("timeframes") or []),
            }
            for row in demo_symbols()
        ]

    _src = SimpleNamespace(
        source_name="p6b_e2e_fixture",
        list_symbol_meta=_list_symbol_meta,
        get_1m_candles=lambda *_a, **_k: [],
    )

    svc.load_candles = _e2e_load_candles  # type: ignore[assignment]
    svc.get_source = lambda: _src  # type: ignore[assignment]
    svc.clear_candle_cache_for_tests()


def _p6b_render_template(name: str, context: dict) -> str:
    from jinja2 import Environment, FileSystemLoader, select_autoescape

    tmpl_dir = _DASHBOARD_STATIC / "templates"
    env = Environment(
        loader=FileSystemLoader(str(tmpl_dir)),
        autoescape=select_autoescape(["html"]),
    )
    html = env.get_template(name).render(**context)
    if os.environ.get("HLM_P4_BROWSER_E2E", "").strip() == "1":
        inject = (
            "<style id=\"hlm-p4-e2e-toolbar-unblock\">"
            "#opiE2eDiagBar{display:none!important;}</style>"
        )
        if "</head>" in html:
            html = html.replace("</head>", inject + "</head>", 1)
    return html


def _apply_p5_env() -> None:
    os.environ.setdefault("HLM_HEDGE_STOP_NATIVE_AMEND", "1")
    os.environ.setdefault("HLM_PARTIAL_TP_NATIVE_AMEND", "1")
    os.environ.setdefault("HLM_REHEDGE_NATIVE_AMEND", "1")
    os.environ.setdefault("HLM_REHEDGE_EXECUTION_ENABLED", "1")
    os.environ.setdefault("HLM_CLOSE_REST_EXECUTION_ENABLED", "1")
    os.environ.setdefault("HLM_HEDGE_EXECUTION_ENABLED", "1")
    os.environ.setdefault("HLM_HEDGE_EXECUTION_SCOPE", "initial_p1hfg")
    os.environ.setdefault("HLM_AUTONOMOUS_WORKER_ENABLED", "1")
    os.environ.setdefault("HLM_AUTONOMOUS_OBSERVE_ONLY", "0")
    os.environ.setdefault("HLM_LIVE_PREVIEW_ENABLED", "1")
    os.environ.setdefault("HLM_LIVE_USER_REAL_ARMED", "1")
    os.environ.setdefault("HLM_LIVE_REAL_WRITES", "1")
    os.environ.setdefault("HLM_LIVE_READINESS_MOCK", "1")
    os.environ.setdefault("HLM_LIVE_V1_POLICY", "1")
    os.environ.setdefault("HLM_LIVE_MOCK_EXECUTION", "1")
    os.environ.setdefault("HLM_ALLOW_STATE_WRITES", "1")
    os.environ.setdefault("HLM_TRADE_COORDINATOR_ENFORCEMENT", "off")
    os.environ.setdefault("HLM_FORBID_LIVE_EXCHANGE_WRITES", "1")
    os.environ.setdefault("HLM_TEST_ALLOW_EXCHANGE_MOCK", "1")
    os.environ.setdefault("HLM_E2E_REGISTRY_SETUP", P5_SETUP)
    os.environ.pop("HLM_AUDIT_READ_ONLY", None)
    os.environ.pop("HLM_DIAGNOSTIC_READ_ONLY", None)


def _enrich_session_for_coordinator_after_long_fill(
    sess: dict[str, Any],
    *,
    qty: str,
    live_sid: str,
) -> dict[str, Any]:
    """P6D: seed position authority + accounting so coordinator allows HEDGE_OPEN_50 dispatch."""
    from research_charts.hlm_position_authority_v1 import CONFIRMED_ACTIVE, CONFIRMED_FLAT

    out = dict(sess or {})
    tg = int(out.get("trade_generation") or out.get("entry_order_link_generation") or 1)
    out["trade_generation"] = tg
    out.setdefault("entry_order_link_generation", tg)
    out["real_session_active"] = True
    out["pending_entry_session_active"] = False
    out["entry_submit_status"] = "ORDER_CONFIRMED"
    out["open_orders_snapshot_ok"] = True
    out["accounting"] = {"long_qty": str(qty), "short_qty": str((out.get("accounting") or {}).get("short_qty") or "0")}
    out["position_authority"] = {
        "source": "e2e_ws_long_fill",
        "data_validity": "valid",
        "freshness": "fresh",
        "long_state": CONFIRMED_ACTIVE,
        "short_state": CONFIRMED_FLAT,
        "observed_rest_long_qty": str(qty),
        "observed_rest_short_qty": "0",
        "snapshot_timestamp": time.time(),
        "symbol": SYMBOL,
        "live_setup_id": live_sid,
        "trade_generation": tg,
    }
    lc = dict(out.get("hedge_lifecycle_p1hfg") or {})
    lc.setdefault("schema", "p1hfg_v1")
    if str(lc.get("hedge_state") or "") in ("", "HEDGE_TRIGGER_ALREADY_CROSSED", None):
        lc["hedge_state"] = "HEDGE_PREPARED"
    else:
        lc.setdefault("hedge_state", "HEDGE_PREPARED")
    lc.setdefault("hedge_target_qty", "250")
    lc["blockers"] = [
        b
        for b in (lc.get("blockers") or [])
        if str(b)
        not in (
            "coordinator_action_not_allowed",
            "positions_snapshot_invalid",
            "HEDGE_TRIGGER_ALREADY_CROSSED",
        )
    ]
    out["hedge_lifecycle_p1hfg"] = lc
    return out


def _reload_real_session(exec_root: Path, sid: str) -> dict[str, Any]:
    from research_charts.hlm_live_real_store_v1 import load_real_session

    return load_real_session(SYMBOL, sid, root=exec_root) or {}


def _save_real_session_doc(sess: dict[str, Any], exec_root: Path, sid: str) -> dict[str, Any]:
    from research_charts.hlm_live_real_store_v1 import HlmSessionRevisionStaleError, load_real_session, save_real_session

    pending = dict(sess)
    for _ in range(4):
        try:
            on_disk = load_real_session(SYMBOL, sid, root=exec_root) or {}
            merged = dict(on_disk)
            for key, val in pending.items():
                if key == "state_revision":
                    continue
                merged[key] = val
            save_real_session(merged, root=exec_root)
            return merged
        except HlmSessionRevisionStaleError:
            continue
    save_real_session(pending, root=exec_root)
    return pending


def _run_productive_rehedge_coordination(
    *,
    sess: dict[str, Any],
    executor: Any,
    om: P5IncidentFakeOM,
    live_sid: str,
    preview_root: Path,
) -> dict[str, Any]:
    from research_charts.hlm_live_rehedge_coordination_v1 import process_rehedge_coordination_tick_v1
    from research_charts.hlm_live_store_v1 import load_preview, resolve_live_preview_dir

    preview = load_preview(SYMBOL, live_sid, root=resolve_live_preview_dir()) or {}
    open_orders = om.fetch_open_orders(SYMBOL)
    base = live_sid.replace("-live", "")
    acc = SimpleNamespace(
        long_qty=Decimal(om._long_qty or "0"),
        short_qty=Decimal(om._short_qty or "0"),
        short_avg=Decimal("0.04922"),
    )
    return process_rehedge_coordination_tick_v1(
        symbol=SYMBOL,
        live_setup_id=live_sid,
        session_doc=sess,
        preview=preview,
        accounting=acc,
        executor=executor,
        open_orders=open_orders,
        submit_qty_amend_fn=lambda body: executor.submit_hedge_conditional_qty_amend(
            symbol=SYMBOL,
            order_id=str(body.get("order_id") or ""),
            qty=str(body.get("qty") or ""),
            order_link_id=body.get("order_link_id"),
            open_orders=open_orders,
        ),
        cancel_close_rest_fn=lambda row: executor.cancel_setup_order(
            symbol=SYMBOL,
            setup_id=base,
            order_id=str(row.get("order_id") or ""),
            order_link_id=row.get("order_link_id"),
        ),
    )


def _enrich_e2e_position_authority(
    sess: dict[str, Any],
    *,
    long_qty: str,
    short_qty: str,
    live_sid: str,
    executor: Any,
) -> dict[str, Any]:
    from research_charts.hlm_position_authority_integration_v1 import (
        accounting_hint_from_values,
        update_position_authority_from_reconcile,
    )
    from research_charts.hlm_position_authority_v1 import CONFIRMED_ACTIVE, CONFIRMED_FLAT

    out = dict(sess or {})
    out["open_orders_snapshot_ok"] = True
    out["accounting"] = {"long_qty": str(long_qty), "short_qty": str(short_qty)}
    rec = executor.reconcile_positions(symbol=SYMBOL) if executor is not None else {"ok": False}
    if isinstance(rec, dict) and rec.get("ok"):
        _norm, pa = update_position_authority_from_reconcile(
            symbol=SYMBOL,
            live_setup_id=live_sid,
            trade_generation=out.get("trade_generation"),
            reconcile=rec,
            accounting=accounting_hint_from_values(
                long_qty=Decimal(long_qty),
                short_qty=Decimal(short_qty),
            ),
        )
        out["position_authority"] = pa
    else:
        out["position_authority"] = {
            "source": "e2e_position_enrich",
            "data_validity": "valid",
            "freshness": "fresh",
            "long_state": CONFIRMED_ACTIVE if Decimal(long_qty) > 0 else CONFIRMED_FLAT,
            "short_state": CONFIRMED_ACTIVE if Decimal(short_qty) > 0 else CONFIRMED_FLAT,
            "observed_rest_long_qty": str(long_qty),
            "observed_rest_short_qty": str(short_qty),
            "current_long_qty": str(long_qty),
            "current_short_qty": str(short_qty),
            "snapshot_timestamp": time.time(),
            "symbol": SYMBOL,
            "live_setup_id": live_sid,
            "trade_generation": int(out.get("trade_generation") or 1),
        }
    return out


def _enrich_session_after_partial_tp_fill(
    sess: dict[str, Any],
    *,
    long_qty: str,
    short_qty: str,
    live_sid: str,
) -> dict[str, Any]:
    from research_charts.hlm_position_authority_v1 import CONFIRMED_ACTIVE

    out = dict(sess or {})
    out["hedge_close_25_fill_confirmed"] = True
    out["open_orders_snapshot_ok"] = True
    out["accounting"] = {"long_qty": str(long_qty), "short_qty": str(short_qty)}
    pa = dict(out.get("position_authority") or {})
    pa.update(
        {
            "source": "e2e_partial_tp_fill",
            "data_validity": "valid",
            "freshness": "fresh",
            "long_state": CONFIRMED_ACTIVE,
            "short_state": CONFIRMED_ACTIVE if Decimal(short_qty) > 0 else "CONFIRMED_FLAT",
            "observed_rest_long_qty": str(long_qty),
            "observed_rest_short_qty": str(short_qty),
            "current_long_qty": str(long_qty),
            "current_short_qty": str(short_qty),
            "snapshot_timestamp": time.time(),
            "symbol": SYMBOL,
            "live_setup_id": live_sid,
            "trade_generation": int(out.get("trade_generation") or 1),
        }
    )
    out["position_authority"] = pa
    lc = dict(out.get("hedge_lifecycle_p1hfg") or {})
    lc["tp_state"] = "TP_FILLED"
    lc["first_tp_done"] = True
    out["hedge_lifecycle_p1hfg"] = lc
    return out


def _patch_worker_support(om: P5IncidentFakeOM, paths: dict[str, Path]) -> Any:
    from research_charts.hlm_hedge_worker_snapshot_v1 import WorkerOpenOrdersSnapshot
    from research_charts.hlm_live_exchange_snapshot_v1 import LiveExchangeSnapshot
    from research_charts.hlm_live_real_execution_v1 import HlmLiveRealExecutor
    from research_charts.hlm_live_real_session_v1 import HlmLiveRealSession
    import research_charts.hlm_bybit_readonly_v1 as ro
    import research_charts.hlm_live_preflight_v1 as pf

    ex = HlmLiveRealExecutor(order_manager=om)
    preview_root = paths["preview"]

    def _snap() -> LiveExchangeSnapshot:
        long_qty = Decimal(om._long_qty or "0")
        readiness_variant = "B" if long_qty > 0 else "A"
        last = om._override_last_price or Decimal("0.04935")
        return LiveExchangeSnapshot(
            symbol=SYMBOL,
            data_source="P5_E2E",
            variant=readiness_variant,
            long_qty=long_qty,
            short_qty=Decimal(om._short_qty or "0"),
            long_avg=Decimal("0.04927"),
            short_avg=Decimal("0.04922"),
            planned_q0=Decimal("500"),
            open_orders=[],
            last_price=last,
            mark_price=last,
        )

    import research_charts.hlm_live_order_prepare_v1 as prep_mod

    prep_mod.exchange_snapshot_for_preview = lambda preview, body: _snap()  # type: ignore[assignment]
    HlmLiveRealSession.reconcile_exchange_snapshot = lambda self: _snap()  # type: ignore[assignment]

    import research_charts.hlm_hedge_worker_snapshot_v1 as wos

    wos.fetch_worker_open_orders = lambda sym, executor: WorkerOpenOrdersSnapshot(  # type: ignore[assignment]
        ok=True, orders=tuple(om.fetch_open_orders(sym)), source="p5_e2e"
    )
    import research_charts.hlm_live_partial_tp_bind_v1 as tp_bind

    tp_bind.fetch_open_order_rows = lambda executor, symbol: om.fetch_open_orders(symbol)  # type: ignore[assignment]

    import research_charts.hlm_live_flat_position_reconcile_v1 as flat_rec

    flat_rec.needs_flat_position_lifecycle_reconcile = lambda _d: False  # type: ignore[assignment]
    flat_rec.maybe_flat_reconcile_at_worker_tick = lambda **kw: None  # type: ignore[assignment]

    def _wallet(**_k):
        return {"ok": True, "result": {"list": [{"coin": [{"coin": "USDT", "availableBalance": "100000"}]}]}}

    ro.fetch_wallet_balance = _wallet  # type: ignore[assignment]
    pf.fetch_wallet_balance = _wallet  # type: ignore[assignment]
    pf.fetch_linear_last_price_public = lambda _s: om._override_last_price or Decimal("0.04935")
    pf.private_read_status = lambda: {"private_read_enabled": True, "order_execution_disabled": True}
    ro.private_read_status = pf.private_read_status  # type: ignore[assignment]

    worker_dir = paths["ud"] / "hlm_worker"
    worker_dir.mkdir(parents=True, exist_ok=True)
    import research_charts.hlm_worker_status_v1 as wst

    wst.worker_data_dir = lambda: worker_dir  # type: ignore[assignment]

    import research_charts.hlm_live_finalize_v1 as fin_mod

    def _e2e_finalize(session, preview, body, mode, **kwargs):
        if preview is not None:
            preview["sync_state"] = {"status": "SYNCED", "reasons": []}
        return {"ok": True, "mode": str(mode), "e2e": "p5"}

    fin_mod.finalize_preview_from_session = _e2e_finalize  # type: ignore[assignment]

    def _fetch_open_orders_e2e(symbol: str) -> dict[str, Any]:
        sym = str(symbol or "").upper()
        return {
            "ok": True,
            "symbol": sym,
            "orders": [
                {
                    "orderId": str(r.get("orderId") or ""),
                    "orderLinkId": str(r.get("orderLinkId") or ""),
                    "symbol": sym,
                    "orderStatus": str(r.get("orderStatus") or "New"),
                    "price": r.get("price"),
                    "triggerPrice": r.get("triggerPrice"),
                    "qty": str(r.get("qty") or ""),
                    "leavesQty": str(r.get("leavesQty") or r.get("qty") or "0"),
                }
                for r in om.fetch_open_orders(sym)
            ],
        }

    ro.fetch_open_orders = _fetch_open_orders_e2e  # type: ignore[assignment]
    return ex


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=3225)
    parser.add_argument("--root", type=Path, required=True)
    args = parser.parse_args()
    _apply_p5_env()
    paths = _configure_env(args.root)
    om = install_p5_fake_exchange()
    executor = _patch_worker_support(om, paths)

    import research_charts.hlm_manual_sim_lab_v1 as lab_mod
    import research_charts.hlm_setup_registry_v1 as reg_mod
    import research_charts.workspace_session as ws_mod
    from fastapi import Body, FastAPI, Query
    from fastapi.responses import HTMLResponse
    from fastapi.staticfiles import StaticFiles
    from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache
    from research_charts.hlm_live_service_v1 import (
        live_drag,
        live_get,
        live_prepare,
        live_real_state,
        live_start,
        live_validate,
    )
    from research_charts.hlm_manual_sim_service_v1 import sim_prepare_entry
    from research_charts.workspace_session import get_workspace, reset_workspace_for_tests

    ud = paths["ud"]
    ws_mod.USER_DATA_DIR = ud
    ws_mod.DRAWINGS_PATH = ud / "drawings.json"
    ws_mod.SETTINGS_PATH = ud / "indicator_settings.json"
    ws_mod.OVERLAY_FLAGS_PATH = ud / "research_overlay_flags.json"
    reg_mod._registry_path = lambda: ud / "hlm_symbol_setups.json"
    lab_mod._LAB_DIR_FN = lambda: ud / "sim_lab"
    clear_instrument_cache_for_tests()
    prime_instrument_cache(SYMBOL, _DOGE)
    (ud / "hlm_symbol_setups.json").write_text(json.dumps({SYMBOL: P5_SETUP}), encoding="utf-8")
    reset_workspace_for_tests()

    live_sid = f"{P5_SETUP}-live"
    exec_root = paths["real_exec"]
    preview_root = paths["preview"]

    drag_events: list[dict[str, Any]] = []
    drawing_event_log: list[dict[str, Any]] = []
    state_poll_log: list[dict[str, Any]] = []

    p6e_lifecycle = os.environ.get("HLM_E2E_P6E_LIFECYCLE", "").strip() == "1"
    p6d_pointer = os.environ.get("HLM_E2E_P6D_POINTER", "").strip() == "1"
    p6b_original = os.environ.get("HLM_E2E_P6B_ORIGINAL_DASHBOARD", "").strip() == "1"
    if p6b_original or p6d_pointer or p6e_lifecycle:
        os.environ.setdefault("HLM_E2E_P6_SEPARATION", "1")
        os.environ.setdefault("HLM_DEV_MODE", "1")
        os.environ.setdefault("HLM_SIM_ENABLED", "1")
        _patch_p6b_market_fixtures()
    if p6d_pointer or p6e_lifecycle:
        os.environ["HLM_TRADE_COORDINATOR_ENFORCEMENT"] = "1"
        os.environ.setdefault("HLM_EXECUTION_TRACE_MODE", "FULL")
        os.environ.setdefault("HLM_HEDGE_EXECUTION_ENABLED", "1")
        os.environ.setdefault("HLM_LIVE_USER_REAL_ARMED", "1")
        os.environ.setdefault("HLM_LIVE_REAL_WRITES", "1")
        os.environ.setdefault("HLM_LIVE_MOCK_EXECUTION", "1")
    if p6e_lifecycle:
        os.environ.setdefault("HLM_CLOSE_REST_NATIVE_AMEND", "1")

    app = FastAPI()

    @app.get("/api/health")
    async def health():
        p6b = os.environ.get("HLM_E2E_P6B_ORIGINAL_DASHBOARD", "").strip() == "1"
        p6d = os.environ.get("HLM_E2E_P6D_POINTER", "").strip() == "1"
        p6e = os.environ.get("HLM_E2E_P6E_LIFECYCLE", "").strip() == "1"
        p6 = os.environ.get("HLM_E2E_P6_SEPARATION", "").strip() == "1"
        e2e = (
            "hlm_p6e_lifecycle"
            if p6e
            else (
                "hlm_p6d_pointer"
                if p6d
                else (
                    "hlm_p6b_original_dashboard"
                    if p6b
                    else ("hlm_p6_separation" if p6 else "hlm_p5_production_chart_failure")
                )
            )
        )
        return {
            "ok": True,
            "e2e": e2e,
            "p5a": os.environ.get("HLM_P5A") == "1",
            "p6_separation": p6,
            "p6e_lifecycle": p6e,
            "p6d_pointer": p6d,
            "p6b_original_dashboard": p6b,
            "coordinator_enforcement": os.environ.get("HLM_TRADE_COORDINATOR_ENFORCEMENT"),
            "setup": P5_SETUP,
            "code_root": str(_CODE_ROOT),
            "dashboard_template": str(_DASHBOARD_STATIC / "templates" / "research_charts.html"),
            "dashboard_route": "/live-charts/research",
            "process": {
                "pid": os.getpid(),
                "harness_root": str(args.root),
                "user_data_dir": str(ud),
                "exec_root": str(exec_root),
                "preview_root": str(preview_root),
                "live_setup_id": live_sid,
                "sim_lab_dir": str(ud / "sim_lab"),
            },
        }

    @app.get("/api/research/e2e/process-identity")
    async def process_identity():
        return {
            "ok": True,
            "pid": os.getpid(),
            "harness_root": str(args.root),
            "user_data_dir": str(ud),
            "exec_root": str(exec_root),
            "preview_root": str(preview_root),
            "live_setup_id": live_sid,
            "sim_lab_dir": str(ud / "sim_lab"),
            "drawings_path": str(ws_mod.DRAWINGS_PATH),
        }

    @app.post("/api/research/e2e/sim-lab-chart-purge")
    async def sim_lab_chart_purge():
        from research_charts.hlm_manual_sim_service_v1 import sim_reset

        return sim_reset(get_workspace(), SYMBOL, confirmed=True)

    @app.post("/api/research/e2e/after-flat-cleanup-for-next-real")
    async def after_flat_cleanup_for_next_real():
        """E2E: after authoritative flat — release stale SIM-owned chart lines; refresh preview (no REAL session mutation)."""
        from research_charts.hlm_manual_sim_service_v1 import sim_reset

        from decimal import Decimal

        from research_charts.hlm_live_flat_position_reconcile_v1 import FLAT_RECONCILE_STATUS
        from research_charts.hlm_live_store_v1 import load_preview, resolve_live_preview_dir
        from research_charts.hlm_live_drawing_ownership_release_v1 import (
            HEDGE_ACTIONS_OWNERSHIP_LIFECYCLE,
            HLM_REAL_OWNER,
            assess_stale_real_hedge_drawing_release,
            release_hedge_drawing_to_sim_prepared,
            release_stale_real_hedge_drawings_for_preview,
        )

        ws = get_workspace()
        sess = _reload_real_session(exec_root, live_sid)
        if sess.get("real_session_active"):
            return {"ok": False, "blocked": True, "reason": "real_session_still_active"}
        sim_out = sim_reset(ws, SYMBOL, confirmed=True)
        preview = load_preview(SYMBOL, live_sid, root=resolve_live_preview_dir()) or {}
        drawing_release = release_stale_real_hedge_drawings_for_preview(
            ws,
            symbol=SYMBOL,
            live_setup_id=live_sid,
            session=sess,
            preview=preview,
            open_orders=[],
            executor=executor,
            operator="p6e_after_flat_cleanup",
        )
        released_orphan: list[dict[str, Any]] = []
        if str(sess.get("entry_submit_status") or "") == FLAT_RECONCILE_STATUS:
            omap = dict(sess.get("order_map") or {})
            terminal = {"ok": True, "terminal_confirmed": True, "reason": "e2e_flat_all_terminal"}
            for drawing in list(ws.drawings.get_drawings(SYMBOL, include_hidden=True)):
                meta = dict(drawing.metadata or {})
                if str(meta.get("owner") or "") != HLM_REAL_OWNER:
                    continue
                action = str(meta.get("hedge_action") or "")
                if action not in HEDGE_ACTIONS_OWNERSHIP_LIFECYCLE:
                    continue
                elig = assess_stale_real_hedge_drawing_release(
                    session=sess,
                    drawing_meta=meta,
                    live_line_ref=None,
                    order_map=omap,
                    open_orders=[],
                    order_terminal=terminal,
                )
                if not elig.get("ok"):
                    continue
                out = release_hedge_drawing_to_sim_prepared(
                    ws,
                    drawing_id=drawing.drawing_id,
                    symbol=SYMBOL,
                    confirmed_price=Decimal(str(drawing.price or "0")),
                )
                if out.get("ok"):
                    released_orphan.append(out)
            if released_orphan:
                ws.persist_drawings()
        return {
            "ok": True,
            "sim_reset": sim_out,
            "drawing_release": drawing_release,
            "released_orphan_real_hedges": released_orphan,
            "trade_generation": sess.get("trade_generation"),
        }

    @app.get("/api/research/e2e/start-readiness")
    async def start_readiness():
        from research_charts.hlm_live_real_store_v1 import load_real_session

        sess = load_real_session(SYMBOL, live_sid, root=exec_root) or {}
        prep = live_prepare(
            get_workspace(),
            {
                "symbol": SYMBOL,
                "planned_long_qty": str(sess.get("planned_long_qty") or "500"),
                "entry_type": "Market",
                "readiness_variant": "B",
                "force_refresh": False,
            },
        )
        val = (prep or {}).get("validation") or {}
        return {
            "ok": True,
            "real_session_active": sess.get("real_session_active"),
            "entry_submit_status": sess.get("entry_submit_status"),
            "trade_generation": sess.get("trade_generation"),
            "ready_for_start": val.get("ready_for_start"),
            "structural_valid": val.get("structural_valid"),
            "execution_locked": val.get("execution_locked"),
            "flat_reconcile_status": sess.get("flat_reconcile_status"),
        }

    @app.get("/api/research/e2e/exchange-inspect")
    async def exchange_inspect():
        return {
            "ok": True,
            "amend_log": om.amend_log[-30:],
            "conditional": om._conditional,
            "conditional_tail": list(om._conditional[-20:]),
            "entry_open": om._entry_open,
            "long_qty": om._long_qty,
            "short_qty": om._short_qty,
            "posts": len(om.posts),
            "trading_stop_posts": [p for path, p in om.posts if "trading-stop" in str(path)][-8:],
            "order_create_posts": [p for path, p in om.posts if str(path).endswith("/order/create")][-12:],
        }

    @app.post("/api/research/e2e/fake-exchange/amend-control")
    async def fake_exchange_amend_control(body: dict = Body(default={})):
        return om.configure_amend_control(body)

    @app.get("/api/research/e2e/drag-events")
    async def get_drag_events():
        return {"ok": True, "events": drag_events[-40:]}

    if not p6b_original:
        @app.post("/api/research/drawings/tool")
        async def drawings_tool(body: dict = Body(default_factory=dict)):
            return get_workspace().set_drawing_tool(str(body.get("tool") or "hline"))
    
        @app.post("/api/research/drawings/event")
        async def drawings_event(body: dict = Body(default_factory=dict)):
            ws = get_workspace()
            ev = dict(body)
            drawing_event_log.append({"ts": time.time(), **ev})
            if str(ev.get("type") or "") == "drag":
                drag_events.append(ev)
            return ws.handle_event(ev)
    
        @app.get("/api/research/overlays")
        async def overlays(symbol: str = Query(...), timeframe: str = Query("5m")):
            ws = get_workspace()
            sym = str(symbol).upper()
            return {
                "success": True,
                "symbol": sym,
                "timeframe": timeframe,
                "overlays": ws.composed_overlays(sym, timeframe, []),
            }
    
        @app.post("/api/research/e2e/place-hline")
        async def e2e_place_hline(body: dict = Body(default_factory=dict)):
            ws = get_workspace()
            ws.set_drawing_tool("hline")
            price = body.get("price")
            if price is None:
                return {"ok": False, "error": "price_required"}
            snap = ws.handle_event(
                {
                    "type": "point",
                    "time": body.get("time") or int(time.time()),
                    "price": float(price),
                    "pane_id": str(body.get("pane_id") or "pane-0"),
                    "symbol": str(body.get("symbol") or SYMBOL).upper(),
                    "timeframe": str(body.get("timeframe") or "5m"),
                }
            )
            did = snap.get("selected_id") or getattr(ws, "_selected_drawing_id", None)
            return {"ok": bool(did), "drawing_id": did, "snapshot_tool": snap.get("tool")}
    
        @app.post("/api/research/e2e/tag-hedge-setup")
        async def e2e_tag_hedge_setup(body: dict = Body(default_factory=dict)):
            from research_charts.hlm_live_drawing_ref_v1 import HLM_LIVE_PREVIEW_OWNERSHIP
            from research_charts.hlm_setup_lane_v1 import live_chart_setup_id, sim_chart_setup_id
    
            ws = get_workspace()
            did = str(body.get("drawing_id") or "")
            setup = str(body.get("hedge_setup_id") or P5_SETUP)
            if not did:
                return {"ok": False, "error": "drawing_id_required"}
            drawing = ws.drawings.get_drawing(did)
            if drawing is None:
                return {"ok": False, "error": "drawing_not_found"}
            meta = dict(drawing.metadata or {})
            live_lane = str(body.get("drawing_lane") or body.get("live_lane") or "").strip().lower() == "live"
            if not live_lane:
                live_lane = str(meta.get("owner") or meta.get("ownership") or "").strip() in (
                    HLM_LIVE_PREVIEW_OWNERSHIP,
                    "HLM_LIVE_REAL",
                    "HLM_REAL",
                )
            meta["hedge_setup_id"] = live_chart_setup_id(setup) if live_lane else sim_chart_setup_id(setup)
            updated = ws._trp["dc_replace"](drawing, metadata=meta)
            ws.drawings.update_drawing(updated)
            ws.persist_drawings()
            return {"ok": True, "drawing_id": did, "hedge_setup_id": meta.get("hedge_setup_id"), "drawing_lane": "live" if live_lane else "sim"}
    
        @app.get("/api/research/hlm/status")
        async def hlm_status_route(symbol: str = Query(...)):
            from research_charts.hlm_hedge_service_v1 import hlm_status
    
            return hlm_status(get_workspace(), symbol=str(symbol).upper())
    
        @app.post("/api/research/hlm/hedge/assign")
        async def hedge_assign(body: dict = Body(default_factory=dict)):
            from research_charts.hlm_hedge_assign_resolve_v1 import resolve_assign_drawing_id
            from research_charts.hlm_hedge_service_v1 import assign_hedge_action
    
            ws = get_workspace()
            did = resolve_assign_drawing_id(
                ws,
                drawing_id=str(body.get("drawing_id") or "") or None,
                overlay_id=str(body.get("overlay_id") or "") or None,
            )
            return assign_hedge_action(
                ws,
                drawing_id=did,
                hedge_action=str(body.get("hedge_action") or ""),
                trigger_direction=body.get("trigger_direction"),
                drawing_lane=body.get("drawing_lane"),
            )
    
        @app.post("/api/research/hlm/sim/entry/prepare")
        async def sim_prepare(body: dict = Body(default_factory=dict)):
            return sim_prepare_entry(get_workspace(), body)
    
        @app.post("/api/research/hlm/live/preview/prepare")
        async def preview_prepare(body: dict = Body(default_factory=dict)):
            return live_prepare(get_workspace(), body)
    
        @app.post("/api/research/hlm/live/preview/validate")
        async def preview_validate(body: dict = Body(default_factory=dict)):
            return live_validate(body, session=get_workspace())
    
        @app.get("/api/research/hlm/live/preview")
        async def preview_get(symbol: str, finalize: str = "light"):
            ws = get_workspace()
            return live_get({"symbol": symbol, "finalize": finalize}, session=ws)
    
        @app.get("/api/research/e2e/probe-live-get")
        async def probe_live_get(symbol: str = Query("DOGEUSDT"), finalize: str = Query("full")):
            """Surface live_get bugs (e.g. UnboundLocalError) without bypass."""
            ws = get_workspace()
            try:
                out = live_get({"symbol": str(symbol).upper(), "finalize": finalize}, session=ws)
                return {"ok": True, "live_get": out}
            except Exception as exc:
                import traceback
    
                return {
                    "ok": False,
                    "error_type": type(exc).__name__,
                    "error": str(exc),
                    "traceback": traceback.format_exc()[-1200:],
                }
    
        @app.post("/api/research/hlm/live/preview/drag")
        async def preview_drag(body: dict = Body(default_factory=dict)):
            return live_drag(get_workspace(), body)
    
        @app.post("/api/research/hlm/live/start")
        async def live_start_route(body: dict = Body(default_factory=dict)):
            out = live_start(body)
            return {"success": bool(out.get("ok")), **out}
    
        @app.post("/api/research/hlm/live/real/state")
        async def real_state_route(body: dict = Body(default_factory=dict)):
            state_poll_log.append({"ts": time.time(), "body": {k: body.get(k) for k in ("ui_poll", "full_state")}})
            return live_real_state(body)
    

    if p6b_original:
        from research_charts.api import build_router

        async def _p6b_auth():
            return {"username": "hlm-p6b-e2e"}

        app.include_router(build_router(require_auth=_p6b_auth, render_template=_p6b_render_template))

        @app.get("/api/research/e2e/p6b/page-identity")
        async def p6b_page_identity():
            rc = _DASHBOARD_STATIC / "templates" / "research_charts.html"
            return {
                "ok": True,
                "dashboard_route": "/live-charts/research",
                "template_path": str(rc),
                "template_exists": rc.is_file(),
                "not_p6_separation_shell": True,
            }

        @app.post("/api/research/e2e/place-hline")
        async def e2e_place_hline_p6b(body: dict = Body(default_factory=dict)):
            ws = get_workspace()
            ws.set_drawing_tool("hline")
            price = body.get("price")
            if price is None:
                return {"ok": False, "error": "price_required"}
            snap = ws.handle_event(
                {
                    "type": "point",
                    "time": body.get("time") or int(time.time()),
                    "price": float(price),
                    "pane_id": str(body.get("pane_id") or "pane-0"),
                    "symbol": str(body.get("symbol") or SYMBOL).upper(),
                    "timeframe": str(body.get("timeframe") or "5m"),
                }
            )
            did = snap.get("selected_id") or getattr(ws, "_selected_drawing_id", None)
            return {"ok": bool(did), "drawing_id": did, "snapshot_tool": snap.get("tool")}

        @app.post("/api/research/e2e/tag-hedge-setup")
        async def e2e_tag_hedge_setup_p6b(body: dict = Body(default_factory=dict)):
            from research_charts.hlm_live_drawing_ref_v1 import HLM_LIVE_PREVIEW_OWNERSHIP
            from research_charts.hlm_setup_lane_v1 import live_chart_setup_id, sim_chart_setup_id

            ws = get_workspace()
            did = str(body.get("drawing_id") or "")
            setup = str(body.get("hedge_setup_id") or P5_SETUP)
            if not did:
                return {"ok": False, "error": "drawing_id_required"}
            drawing = ws.drawings.get_drawing(did)
            if drawing is None:
                return {"ok": False, "error": "drawing_not_found"}
            meta = dict(drawing.metadata or {})
            live_lane = str(body.get("drawing_lane") or body.get("live_lane") or "").strip().lower() == "live"
            if not live_lane:
                live_lane = str(meta.get("owner") or meta.get("ownership") or "").strip() in (
                    HLM_LIVE_PREVIEW_OWNERSHIP,
                    "HLM_LIVE_REAL",
                    "HLM_REAL",
                )
            meta["hedge_setup_id"] = live_chart_setup_id(setup) if live_lane else sim_chart_setup_id(setup)
            updated = ws._trp["dc_replace"](drawing, metadata=meta)
            ws.drawings.update_drawing(updated)
            ws.persist_drawings()
            return {
                "ok": True,
                "drawing_id": did,
                "hedge_setup_id": meta.get("hedge_setup_id"),
                "drawing_lane": "live" if live_lane else "sim",
            }

    @app.post("/api/research/e2e/ws-long-fill")
    async def ws_long_fill(body: dict = Body(default_factory=dict)):
        from research_charts.hlm_autonomous_worker_v1 import inject_ws_message_for_tests, reconcile_owned_session
        from research_charts.hlm_live_real_store_v1 import load_real_session
        from research_charts.hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF

        qty = str(body.get("qty") or "500")
        px = str(body.get("price") or "0.04927")
        om._long_qty = qty
        sess = load_real_session(SYMBOL, live_sid, root=exec_root) or {}
        entry = (sess.get("order_map") or {}).get(LIVE_ENTRY_REF) or {}
        oid = str(entry.get("order_id") or "p5-entry-1")
        link = str(entry.get("order_link_id") or "")
        ws_msg = {
            "topic": "execution.fast.linear",
            "data": [
                {
                    "symbol": SYMBOL,
                    "execId": f"p5-long-{int(time.time())}",
                    "orderId": oid,
                    "orderLinkId": link,
                    "side": "Buy",
                    "execType": "Trade",
                    "execQty": qty,
                    "execPrice": px,
                    "execTime": str(int(time.time() * 1000)),
                    "positionIdx": 1,
                }
            ],
        }
        inject_ws_message_for_tests(ws_msg)
        hint = {
            "exec_id": ws_msg["data"][0]["execId"],
            "exec_time": ws_msg["data"][0]["execTime"],
            "symbol": SYMBOL,
            "live_setup_id": live_sid,
            "confirmed_long_qty": qty,
        }
        rec = reconcile_owned_session(SYMBOL, live_sid, wake_hint=hint, exec_root=exec_root)
        if os.environ.get("HLM_TRADE_COORDINATOR_ENFORCEMENT", "").strip().lower() in ("1", "true", "yes", "on"):
            from research_charts.hlm_live_real_store_v1 import save_real_session

            sess2 = load_real_session(SYMBOL, live_sid, root=exec_root) or {}
            sess2 = _enrich_session_for_coordinator_after_long_fill(sess2, qty=qty, live_sid=live_sid)
            save_real_session(sess2, root=exec_root)
        return {"ok": True, "reconcile": rec, "coordinator_enriched": True}

    @app.post("/api/research/e2e/worker-tick")
    async def worker_tick(body: dict = Body(default_factory=dict)):
        from research_charts.hlm_hedge_execution_v1 import process_p1hfg_tick
        from research_charts.hlm_live_real_store_v1 import load_real_session
        from research_charts.hlm_live_real_worker_bridge_v1 import process_real_worker_tick
        from research_charts.hlm_live_store_v1 import load_preview, resolve_live_preview_dir

        preview = load_preview(SYMBOL, live_sid, root=resolve_live_preview_dir()) or {}
        sess = load_real_session(SYMBOL, live_sid, root=exec_root) or {}
        hedge_dispatch_only = bool(body.get("hedge_dispatch_only"))
        open_orders = om.fetch_open_orders(SYMBOL)
        tick = process_real_worker_tick(
            symbol=SYMBOL,
            live_setup_id=live_sid,
            setup_id=live_sid,
            executor=executor,
            observe_only=False,
            open_orders=open_orders,
            hedge_dispatch_only=hedge_dispatch_only,
            confirmed_long_qty=Decimal(om._long_qty or "0"),
            worker_position_long_qty=Decimal(om._long_qty or "0"),
            worker_position_short_qty=Decimal(om._short_qty or "0"),
        )
        if hedge_dispatch_only and not ((tick.get("p1hfg_hedge_tick") or {}).get("hedge_events")):
            from research_charts.hlm_live_real_session_v1 import HlmLiveRealSession

            real_sess = HlmLiveRealSession.open(SYMBOL, live_sid, preview_root=preview_root)
            real_sess.executor = executor
            p1 = process_p1hfg_tick(
                symbol=SYMBOL,
                live_setup_id=live_sid,
                setup_id=P5_SETUP,
                preview=preview,
                session_doc=sess,
                accounting=SimpleNamespace(
                    long_qty=Decimal(om._long_qty or "0"),
                    short_qty=Decimal(om._short_qty or "0"),
                ),
                executor=executor,
                open_orders=open_orders,
                open_orders_snapshot_ok=True,
                fresh_positions_fn=lambda **kw: {"long_qty": om._long_qty, "short_qty": om._short_qty},
                submit_hedge_fn=lambda live_line_ref: real_sess.submit_line_order(
                    live_line_ref=live_line_ref,
                    body={"readiness_variant": "B"},
                ),
            )
            tick["p1hfg_fallback"] = p1
        return {"ok": True, "tick": tick, "open_orders": len(open_orders)}

    @app.post("/api/research/e2e/ws-hedge-fill")
    async def ws_hedge_fill(body: dict = Body(default_factory=dict)):
        from research_charts.hlm_autonomous_worker_v1 import enqueue_ws_message
        from research_charts.hlm_live_real_store_v1 import load_real_session

        from research_charts.hlm_live_order_link_v1 import hedge_line_order_link_id

        exec_qty = str(body.get("exec_qty") or "250")
        exec_px = str(body.get("exec_price") or "0.04922")
        sess = load_real_session(SYMBOL, live_sid, root=exec_root) or {}
        hedge_oid = ""
        hedge_ref = ""
        hedge_map: dict[str, Any] = {}
        for ref, row in (sess.get("order_map") or {}).items():
            if str((row or {}).get("hedge_action") or "") == "hedge_open_50":
                hedge_ref = str(ref)
                hedge_map = row if isinstance(row, dict) else {}
                hedge_oid = str(hedge_map.get("order_id") or "")
                break
        if not hedge_oid:
            hedge_oid = str((sess.get("hedge_lifecycle_p1hfg") or {}).get("hedge_order_id") or "")
        link_gen = int(sess.get("entry_order_link_generation") or 1)
        hedge_link = str(hedge_map.get("order_link_id") or "") or hedge_line_order_link_id(
            live_sid, hedge_ref or "ll-hedge-open", generation=link_gen, hedge_action="hedge_open_50"
        )
        om.fill_hedge_conditional(hedge_oid, exec_qty=exec_qty)
        om._short_qty = exec_qty
        row = {
            "symbol": SYMBOL,
            "execId": f"p5-hedge-{int(time.time())}",
            "orderId": hedge_oid,
            "orderLinkId": hedge_link,
            "side": "Sell",
            "execType": "Trade",
            "execQty": exec_qty,
            "execPrice": exec_px,
            "execTime": str(int(time.time() * 1000)),
            "positionIdx": 2,
        }
        enqueue_ws_message({"topic": "execution.fast.linear", "data": [dict(row)]})
        enqueue_ws_message({"topic": "execution.linear", "data": [dict(row)]})
        tick_body = await worker_tick({})
        return {"ok": True, "hedge_order_id": hedge_oid, "worker": tick_body}

    def _omap_by_action(sess: dict[str, Any], action: str) -> tuple[str, dict[str, Any]]:
        for ref, row in (sess.get("order_map") or {}).items():
            if isinstance(row, dict) and str(row.get("hedge_action") or "") == action:
                return str(ref), row
        return "", {}

    async def _enqueue_fill_ws(row: dict[str, Any]) -> None:
        from research_charts.hlm_autonomous_worker_v1 import enqueue_ws_message

        payload = dict(row)
        enqueue_ws_message({"topic": "execution.fast.linear", "data": [payload]})
        enqueue_ws_message({"topic": "execution.linear", "data": [payload]})

    @app.post("/api/research/e2e/ws-partial-tp-fill")
    async def ws_partial_tp_fill(body: dict = Body(default_factory=dict)):
        from research_charts.hlm_live_order_link_v1 import hedge_line_order_link_id
        from research_charts.hlm_live_real_store_v1 import load_real_session

        exec_qty = str(body.get("exec_qty") or "125")
        exec_px = str(body.get("exec_price") or "0.04883")
        sess = load_real_session(SYMBOL, live_sid, root=exec_root) or {}
        tp_ref, tp_map = _omap_by_action(sess, "hedge_close_25")
        tp_oid = str(tp_map.get("order_id") or "")
        link_gen = int(sess.get("entry_order_link_generation") or 1)
        tp_link = str(tp_map.get("order_link_id") or "") or hedge_line_order_link_id(
            live_sid, tp_ref or "ll-hedge-close-25", generation=link_gen, hedge_action="hedge_close_25"
        )
        om._override_last_price = Decimal("0.04840")
        if tp_oid:
            om.fill_conditional_order(tp_oid)
        fill_row = {
            "symbol": SYMBOL,
            "execId": f"p5-tp-{int(time.time())}",
            "orderId": tp_oid or "p5-tp-fill",
            "orderLinkId": tp_link,
            "side": "Buy",
            "execType": "Trade",
            "execQty": exec_qty,
            "execPrice": exec_px,
            "execTime": str(int(time.time() * 1000)),
            "positionIdx": 2,
        }
        await _enqueue_fill_ws(fill_row)
        last_tick: dict[str, Any] = {}
        for _ in range(6):
            last_tick = (await worker_tick({})).get("tick") or {}
        cur_short = Decimal(om._short_qty or "250")
        om._short_qty = format(max(Decimal("0"), cur_short - Decimal(exec_qty)), "f")
        from research_charts.hlm_live_real_store_v1 import save_real_session

        sess_after = _reload_real_session(exec_root, live_sid)
        sess_after = _enrich_session_after_partial_tp_fill(
            sess_after,
            long_qty=str(om._long_qty or "500"),
            short_qty=str(om._short_qty or "125"),
            live_sid=live_sid,
        )
        _save_real_session_doc(sess_after, exec_root, live_sid)
        for _ in range(8):
            last_tick = (await worker_tick({})).get("tick") or {}
        sess_after = _reload_real_session(exec_root, live_sid)
        lc = sess_after.get("hedge_lifecycle_p1hfg") or {}
        return {
            "ok": True,
            "tp_order_id": tp_oid,
            "tp_ref": tp_ref,
            "fill_row": fill_row,
            "short_qty": om._short_qty,
            "long_qty": om._long_qty,
            "close_rest_state": lc.get("close_rest_state"),
            "hedge_close_25_fill_confirmed": sess_after.get("hedge_close_25_fill_confirmed"),
            "worker": last_tick,
        }

    @app.post("/api/research/e2e/ws-close-rest-fill")
    async def ws_close_rest_fill(body: dict = Body(default_factory=dict)):
        from research_charts.hlm_live_close_rest_gate_v1 import CLOSE_REST_AUTO_LINE_REF
        from research_charts.hlm_live_order_link_v1 import hedge_line_order_link_id
        from research_charts.hlm_live_real_store_v1 import load_real_session

        exec_qty = str(body.get("exec_qty") or "125")
        exec_px = str(body.get("exec_price") or "0.04890")
        sess = load_real_session(SYMBOL, live_sid, root=exec_root) or {}
        omap = sess.get("order_map") or {}
        cr_map = omap.get(CLOSE_REST_AUTO_LINE_REF) or {}
        cr_oid = str(cr_map.get("order_id") or lc_cr_oid(sess) or "")
        cr_link = str(
            cr_map.get("order_link_id")
            or hedge_line_order_link_id(live_sid, CLOSE_REST_AUTO_LINE_REF, hedge_action="hedge_close_rest")
        )
        if cr_oid:
            om.fill_conditional_order(cr_oid)
        fill_row = {
            "symbol": SYMBOL,
            "execId": f"p5-cr-{int(time.time())}",
            "orderId": cr_oid or "p5-cr-fill",
            "orderLinkId": cr_link,
            "side": "Buy",
            "execType": "Trade",
            "execQty": exec_qty,
            "execPrice": exec_px,
            "execTime": str(int(time.time() * 1000)),
            "positionIdx": 2,
        }
        await _enqueue_fill_ws(fill_row)
        last_tick: dict[str, Any] = {}
        for _ in range(5):
            last_tick = (await worker_tick({})).get("tick") or {}
        om._short_qty = "0"
        from research_charts.hlm_live_real_store_v1 import save_real_session

        sess_after = _reload_real_session(exec_root, live_sid)
        sess_after = _enrich_e2e_position_authority(
            sess_after,
            long_qty=str(om._long_qty or "500"),
            short_qty="0",
            live_sid=live_sid,
            executor=executor,
        )
        from research_charts.hlm_hedge_lifecycle_v1 import CLOSE_REST_FILLED

        lc_pre = dict(sess_after.get("hedge_lifecycle_p1hfg") or {})
        lc_pre["close_rest_state"] = CLOSE_REST_FILLED
        lc_pre["close_rest_done"] = True
        sess_after["hedge_lifecycle_p1hfg"] = lc_pre
        _save_real_session_doc(sess_after, exec_root, live_sid)
        try:
            coord = _run_productive_rehedge_coordination(
                sess=sess_after, executor=executor, om=om, live_sid=live_sid, preview_root=preview_root
            )
        except Exception as exc:
            coord = {"ok": False, "error": str(exc), "error_type": type(exc).__name__}
        _save_real_session_doc(sess_after, exec_root, live_sid)
        for _ in range(3):
            last_tick = (await worker_tick({})).get("tick") or {}
        sess_after = _reload_real_session(exec_root, live_sid)
        lc = sess_after.get("hedge_lifecycle_p1hfg") or {}
        rh_ref, rh_map = _omap_by_action(sess_after, "re_hedge_50")
        return {
            "ok": True,
            "close_rest_order_id": cr_oid,
            "rehedge_coordination": coord,
            "fill_row": fill_row,
            "short_qty": om._short_qty,
            "rehedge_order_id": rh_map.get("order_id"),
            "rehedge_qty": rh_map.get("limit_qty") or rh_map.get("qty"),
            "close_rest_state": lc.get("close_rest_state"),
            "amend_log_tail": om.amend_log[-8:],
            "worker": last_tick,
            "rh_ref": rh_ref,
        }

    def lc_cr_oid(sess: dict[str, Any]) -> str:
        lc = sess.get("hedge_lifecycle_p1hfg") or {}
        return str(lc.get("close_rest_order_id") or "")

    @app.post("/api/research/e2e/ws-rehedge-fill")
    async def ws_rehedge_fill(body: dict = Body(default_factory=dict)):
        from research_charts.hlm_live_order_link_v1 import hedge_line_order_link_id
        from research_charts.hlm_live_real_store_v1 import load_real_session

        exec_qty = str(body.get("exec_qty") or "125")
        exec_px = str(body.get("exec_price") or "0.04865")
        sess = load_real_session(SYMBOL, live_sid, root=exec_root) or {}
        rh_ref, rh_map = _omap_by_action(sess, "re_hedge_50")
        rh_oid = str(rh_map.get("order_id") or "")
        link_gen = int(sess.get("entry_order_link_generation") or 1)
        rh_link = str(rh_map.get("order_link_id") or "") or hedge_line_order_link_id(
            live_sid, rh_ref or "ll-rehedge", generation=link_gen, hedge_action="re_hedge_50"
        )
        if rh_oid:
            om.fill_conditional_order(rh_oid)
        fill_row = {
            "symbol": SYMBOL,
            "execId": f"p5-rh-{int(time.time())}",
            "orderId": rh_oid or "p5-rh-fill",
            "orderLinkId": rh_link,
            "side": "Sell",
            "execType": "Trade",
            "execQty": exec_qty,
            "execPrice": exec_px,
            "execTime": str(int(time.time() * 1000) + 1),
            "positionIdx": 2,
        }
        await _enqueue_fill_ws(fill_row)
        last_tick: dict[str, Any] = {}
        for _ in range(5):
            last_tick = (await worker_tick({})).get("tick") or {}
        cur_short = Decimal(om._short_qty or "0")
        om._short_qty = format(cur_short + Decimal(exec_qty), "f")
        from research_charts.hlm_live_real_store_v1 import save_real_session

        sess_after = _reload_real_session(exec_root, live_sid)
        sess_after = _enrich_e2e_position_authority(
            sess_after,
            long_qty=str(om._long_qty or "500"),
            short_qty=str(om._short_qty or "0"),
            live_sid=live_sid,
            executor=executor,
        )
        _save_real_session_doc(sess_after, exec_root, live_sid)
        try:
            coord = _run_productive_rehedge_coordination(
                sess=sess_after, executor=executor, om=om, live_sid=live_sid, preview_root=preview_root
            )
        except Exception as exc:
            coord = {"ok": False, "error": str(exc), "error_type": type(exc).__name__}
        _save_real_session_doc(sess_after, exec_root, live_sid)
        for _ in range(3):
            last_tick = (await worker_tick({})).get("tick") or {}
        sess_after = _reload_real_session(exec_root, live_sid)
        lc = sess_after.get("hedge_lifecycle_p1hfg") or {}
        return {
            "ok": True,
            "rehedge_order_id": rh_oid,
            "rehedge_coordination": coord,
            "fill_row": fill_row,
            "short_qty": om._short_qty,
            "close_rest_state": lc.get("close_rest_state"),
            "amend_log_tail": om.amend_log[-8:],
            "worker": last_tick,
        }

    @app.post("/api/research/e2e/set-simulated-market-last")
    async def set_simulated_market_last(body: dict = Body(default_factory=dict)):
        """E2E: move fake last/mark through existing snapshot paths (not trigger-validation bypass)."""
        px = str(body.get("last_price") or "0.04935")
        om._override_last_price = Decimal(px)
        return {
            "ok": True,
            "last_price": px,
            "note": "feeds exchange_snapshot_for_preview and fetch_live_price_snapshot in harness",
        }

    @app.get("/api/research/e2e/close-rest-trigger-check")
    async def close_rest_trigger_check():
        from research_charts.hlm_hedge_lifecycle_v1 import (
            CLOSE_REST_TRIGGER_ALREADY_CROSSED,
            hedge_trigger_crossed_block,
        )
        from research_charts.hlm_live_close_rest_trigger_v1 import initial_close_rest_trigger
        from research_charts.hlm_live_real_store_v1 import load_real_session
        from research_charts.hlm_hedge_schema_v1 import DIRECTION_UP

        sess = load_real_session(SYMBOL, live_sid, root=exec_root) or {}
        lc = sess.get("hedge_lifecycle_p1hfg") or {}
        entry = str(lc.get("confirmed_hedge_entry_price") or "0.04922")
        trig_s = initial_close_rest_trigger(symbol=SYMBOL, confirmed_hedge_entry_price=Decimal(entry))
        trig = Decimal(trig_s)
        last = om._override_last_price or Decimal("0.04935")
        crossed = hedge_trigger_crossed_block(
            trigger_price=trig,
            trigger_direction=DIRECTION_UP,
            last_price=last,
            mark_price=last,
        )
        return {
            "ok": True,
            "hedge_entry": entry,
            "close_rest_trigger": trig_s,
            "simulated_last": format(last, "f"),
            "trigger_crossed": bool(crossed),
            "crossed_state": CLOSE_REST_TRIGGER_ALREADY_CROSSED if crossed else None,
            "placement_allowed": not bool(crossed),
        }

    @app.post("/api/research/e2e/inject-position-hint-zero")
    async def inject_position_hint_zero(body: dict = Body(default_factory=dict)):
        """Simulate invalid/hint-only zero position update while OM retains open qty."""
        sess = _reload_real_session(exec_root, live_sid)
        long_om = str(om._long_qty or body.get("true_long_qty") or "500")
        short_om = str(om._short_qty or body.get("true_short_qty") or "125")
        pa = dict(sess.get("position_authority") or {})
        pa.update(
            {
                "source": "e2e_hint_zero_injection",
                "data_validity": "hint",
                "freshness": "hint_only",
                "current_long_qty": "0",
                "current_short_qty": "0",
                "observed_rest_long_qty": None,
                "observed_rest_short_qty": None,
                "long_state": "CONFIRMED_FLAT",
                "short_state": "CONFIRMED_FLAT",
            }
        )
        sess["position_authority"] = pa
        sess["accounting"] = {"long_qty": long_om, "short_qty": short_om}
        sess["real_session_active"] = True
        _save_real_session_doc(sess, exec_root, live_sid)
        await worker_tick({})
        sess2 = _reload_real_session(exec_root, live_sid)
        return {
            "ok": True,
            "om_long_qty": long_om,
            "om_short_qty": short_om,
            "real_session_active": sess2.get("real_session_active"),
            "position_authority": sess2.get("position_authority"),
            "open_orders": len(om.fetch_open_orders(SYMBOL)),
        }

    @app.post("/api/research/e2e/restore-authoritative-positions")
    async def restore_authoritative_positions():
        sess = _reload_real_session(exec_root, live_sid)
        sess = _enrich_e2e_position_authority(
            sess,
            long_qty=str(om._long_qty or "0"),
            short_qty=str(om._short_qty or "0"),
            live_sid=live_sid,
            executor=executor,
        )
        _save_real_session_doc(sess, exec_root, live_sid)
        return {"ok": True, "position_authority": sess.get("position_authority")}

    async def _ws_exit_fill(
        *,
        side: str,
        position_idx: int,
        exec_qty: str,
        exec_px: str,
        hedge_action: str,
        live_line_ref: str | None = None,
    ):
        from research_charts.hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
        from research_charts.hlm_live_order_link_v1 import hedge_line_order_link_id
        from research_charts.hlm_live_real_store_v1 import load_real_session

        sess = load_real_session(SYMBOL, live_sid, root=exec_root) or {}
        link_gen = int(sess.get("entry_order_link_generation") or 1)
        ref = str(live_line_ref or "")
        if not ref:
            if hedge_action == "main_long_close":
                ref = str(sess.get("entry_live_line_ref") or LIVE_ENTRY_REF)
            elif hedge_action == "hedge_final_close":
                _, rh_row = _omap_by_action(sess, "re_hedge_50")
                ref = str(rh_row.get("live_line_ref") or rh_row.get("chart_line_ref") or "ll-re-hedge-50")
            else:
                ref = LIVE_ENTRY_REF
        link = hedge_line_order_link_id(live_sid, ref, generation=link_gen, hedge_action=hedge_action)
        fill_row = {
            "symbol": SYMBOL,
            "execId": f"p5-exit-{hedge_action}-{int(time.time())}",
            "orderId": f"p5-exit-{hedge_action}",
            "orderLinkId": link,
            "side": side,
            "execType": "Trade",
            "execQty": exec_qty,
            "execPrice": exec_px,
            "execTime": str(int(time.time() * 1000)),
            "positionIdx": position_idx,
        }
        await _enqueue_fill_ws(fill_row)
        last_tick: dict[str, Any] = {}
        for _ in range(6):
            last_tick = (await worker_tick({})).get("tick") or {}
        return fill_row, last_tick

    @app.post("/api/research/e2e/ws-long-exit-fill")
    async def ws_long_exit_fill(body: dict = Body(default_factory=dict)):
        qty = str(body.get("exec_qty") or om._long_qty or "0")
        px = str(body.get("exec_price") or "0.04930")
        om._long_qty = "0"
        fill_row, tick = await _ws_exit_fill(
            side="Sell", position_idx=1, exec_qty=qty, exec_px=px, hedge_action="main_long_close"
        )
        return {"ok": True, "fill_row": fill_row, "long_qty": om._long_qty, "short_qty": om._short_qty, "worker": tick}

    @app.post("/api/research/e2e/ws-short-exit-fill")
    async def ws_short_exit_fill(body: dict = Body(default_factory=dict)):
        import traceback

        try:
            qty = str(body.get("exec_qty") or om._short_qty or "0")
            px = str(body.get("exec_price") or "0.04890")
            if Decimal(qty) <= 0:
                return {"ok": True, "skipped": True, "long_qty": om._long_qty, "short_qty": om._short_qty}
            om._short_qty = "0"
            fill_row, tick = await _ws_exit_fill(
                side="Buy", position_idx=2, exec_qty=qty, exec_px=px, hedge_action="hedge_final_close"
            )
            return {"ok": True, "fill_row": fill_row, "long_qty": om._long_qty, "short_qty": om._short_qty, "worker": tick}
        except Exception as exc:
            return {
                "ok": False,
                "error": str(exc),
                "error_type": type(exc).__name__,
                "trace": traceback.format_exc(),
            }

    @app.post("/api/research/e2e/prepare-consecutive-real-start")
    async def prepare_consecutive_real_start(body: dict = Body(default_factory=dict)):
        """After authoritative flat reconcile — bump generation and refresh preview for next REAL START."""
        import traceback

        from research_charts.hlm_live_flat_position_reconcile_v1 import FLAT_RECONCILE_STATUS
        from research_charts.hlm_live_store_v1 import load_preview, resolve_live_preview_dir, save_preview

        try:
            planned = str(body.get("planned_long_qty") or "400")
            sess = _reload_real_session(exec_root, live_sid)
            if sess.get("real_session_active"):
                return {"ok": False, "blocked": True, "reason": "real_session_still_active"}
            gen = int(sess.get("trade_generation") or 1) + 1
            sess["trade_generation"] = gen
            sess["real_session_active"] = False
            sess["entry_submit_status"] = "IDLE"
            sess["flat_reconcile_status"] = FLAT_RECONCILE_STATUS
            sess.pop("order_map", None)
            sess.pop("pending_intents", None)
            _save_real_session_doc(sess, exec_root, live_sid)
            preview_root = resolve_live_preview_dir()
            preview = load_preview(SYMBOL, live_sid, root=preview_root) or {}
            preview.update({"symbol": SYMBOL, "live_setup_id": live_sid, "planned_long_qty": planned})
            preview["strategy"] = {**(preview.get("strategy") or {}), "planned_long_qty": planned}
            for row in preview.get("hedge_actions") or []:
                if isinstance(row, dict) and row.get("hedge_action") == "main_long_open":
                    row["qty"] = planned
            save_preview(preview, root=preview_root)
            prep_out = live_prepare(
                get_workspace(),
                {
                    "symbol": SYMBOL,
                    "planned_long_qty": planned,
                    "entry_type": "Market",
                    "readiness_variant": "B",
                    "force_refresh": True,
                },
            )
            validation = (prep_out or {}).get("validation") or {}
            return {
                "ok": True,
                "trade_generation": gen,
                "planned_long_qty": planned,
                "ready_for_start": validation.get("ready_for_start"),
                "preview": prep_out,
            }
        except Exception as exc:
            return {
                "ok": False,
                "error": str(exc),
                "error_type": type(exc).__name__,
                "trace": traceback.format_exc(),
            }

    @app.post("/api/research/e2e/invoke-flat-reconcile")
    async def invoke_flat_reconcile():
        import research_charts.hlm_live_flat_position_reconcile_v1 as flat_rec
        from research_charts.hlm_live_flat_position_reconcile_v1 import reconcile_flat_position_lifecycle_session
        from research_charts.hlm_live_store_v1 import load_preview, resolve_live_preview_dir

        preview = load_preview(SYMBOL, live_sid, root=resolve_live_preview_dir()) or {}
        sess = _reload_real_session(exec_root, live_sid)
        om._conditional = []
        om._entry_open = []
        flat_rec.needs_flat_position_lifecycle_reconcile = lambda _d: True  # type: ignore[assignment]
        flat_rec.maybe_flat_reconcile_at_worker_tick = lambda **kw: None  # type: ignore[assignment]

        def _flat_snap() -> dict[str, Any]:
            return {
                "ok": True,
                "long_qty": 0.0,
                "short_qty": 0.0,
                "open_orders_total": 0,
                "entry_open_matches": 0,
                "positions_ok": True,
                "open_orders_ok": True,
            }

        out = reconcile_flat_position_lifecycle_session(
            symbol=SYMBOL,
            live_setup_id=live_sid,
            session=sess,
            executor=executor,
            preview=preview,
            preview_root=preview_root,
            persist_preview=True,
            exec_root=exec_root,
            exchange_snapshot=_flat_snap(),
            strict_entry_fill_proof=True,
            operator="p6e_e2e_flat_reconcile",
            workspace=get_workspace(),
        )
        sess_after = _reload_real_session(exec_root, live_sid)
        return {
            "ok": True,
            "flat_out": out,
            "long_qty": om._long_qty,
            "short_qty": om._short_qty,
            "real_session_active": sess_after.get("real_session_active"),
            "entry_submit_status": sess_after.get("entry_submit_status"),
            "trade_generation": sess_after.get("trade_generation"),
        }

    @app.get("/api/research/e2e/sim-real-isolation-snapshot")
    async def sim_real_isolation_snapshot():
        posts_before = len(om.posts)
        return {
            "ok": True,
            "exchange_posts": posts_before,
            "hlm_forbid_live_exchange_writes": os.environ.get("HLM_FORBID_LIVE_EXCHANGE_WRITES"),
            "long_qty": om._long_qty,
            "short_qty": om._short_qty,
        }

    @app.get("/api/research/e2e/session-snapshot")
    async def session_snapshot():
        from research_charts.hlm_live_real_store_v1 import load_real_session
        from research_charts.hlm_live_store_v1 import load_preview, resolve_live_preview_dir

        from research_charts.hlm_live_hedge_overlay_v1 import build_real_hedge_open_overlay

        sess = load_real_session(SYMBOL, live_sid, root=exec_root) or {}
        preview = load_preview(SYMBOL, live_sid, root=resolve_live_preview_dir()) or {}
        ws = get_workspace()
        ovs = ws.composed_overlays(SYMBOL, "5m", [])
        canonical_hedge_ov = build_real_hedge_open_overlay(
            symbol=SYMBOL,
            setup_id=live_sid,
            session=sess,
            preview=preview,
        )
        return {
            "ok": True,
            "session": sess,
            "preview_revision": preview.get("revision"),
            "action_lines": preview.get("action_lines"),
            "order_map": sess.get("order_map"),
            "lifecycle": sess.get("hedge_lifecycle_p1hfg"),
            "canonical_hedge_open_real_overlay": canonical_hedge_ov,
            "overlay_summary": [
                {
                    "id": o.get("id"),
                    "price": o.get("price"),
                    "hlm_exit_kind": (o.get("metadata") or {}).get("hlm_exit_kind"),
                    "hedge_action": (o.get("metadata") or {}).get("hedge_action"),
                    "drawing_id": (o.get("metadata") or {}).get("drawing_id"),
                }
                for o in ovs
                if isinstance(o, dict)
            ],
        }

    shell = _REPO_ROOT / "hedge_line_manager_v1" / "tools" / "hlm_p5_production_chart_failure_e2e_shell.html"
    p6_shell = _REPO_ROOT / "hedge_line_manager_v1" / "tools" / "hlm_separation_p6_productive_e2e_shell.html"
    p5a_bridge = _REPO_ROOT / "hedge_line_manager_v1" / "tools" / "hlm_p5a_production_parent_bridge_v1.js"

    @app.get("/api/research/e2e/isolation-proof")
    async def isolation_proof():
        return {
            "ok": True,
            "hlm_forbid_live_exchange_writes": os.environ.get("HLM_FORBID_LIVE_EXCHANGE_WRITES"),
            "hlm_test_allow_exchange_mock": os.environ.get("HLM_TEST_ALLOW_EXCHANGE_MOCK"),
            "isolation_root": str(args.root.resolve()),
            "symbol": SYMBOL,
            "setup": P5_SETUP,
            "exchange_post_count": len(getattr(om, "posts", []) or []),
            "no_production_credentials": not bool(os.environ.get("BYBIT_API_KEY")),
        }

    if os.environ.get("HLM_E2E_P6_SEPARATION", "").strip() == "1":

        @app.post("/api/research/e2e/p6/seed-dual-price-status")
        async def p6_seed_dual_price(body: dict = Body(default={})):
            from research_charts.hlm_drawing_ownership_v1 import HLM_SIM_OWNER
            from research_charts.hlm_hedge_schema_v1 import build_hedge_metadata
            from research_charts.hlm_hedge_service_v1 import (
                _canonical_exchange_trigger_for_status_line,
                assign_hedge_action,
                hlm_status,
                list_hedge_lines,
            )
            from research_charts.hlm_live_real_store_v1 import load_real_session, save_real_session

            ws = get_workspace()
            chart_px = Decimal(str(body.get("chart_price") or "0.04908"))
            exch_px = str(body.get("exchange_trigger_price") or "0.04883")
            chart_f = float(chart_px)
            d = None
            for drawing in ws.drawings.get_drawings(SYMBOL, include_hidden=True):
                if drawing.drawing_type != "hline":
                    continue
                meta0 = dict(drawing.metadata or {})
                if meta0.get("hedge_action") != "hedge_close_25":
                    continue
                if abs(float(drawing.price or 0) - chart_f) > 0.00002:
                    continue
                d = drawing
                break
            if d is None:
                d = ws._trp["make_hline"](symbol=SYMBOL, price=chart_f, created_on_timeframe="5m")
                d.metadata = build_hedge_metadata(
                    hedge_action="hedge_close_25",
                    trigger_direction="up",
                    hedge_setup_id=P5_SETUP,
                )
                d.metadata["owner"] = HLM_SIM_OWNER
                ws.drawings.add_drawing(d)
                ws.persist_drawings()
                assign_hedge_action(
                    ws,
                    drawing_id=d.drawing_id,
                    hedge_action="hedge_close_25",
                    trigger_direction="up",
                    drawing_lane="live",
                )
                ws.persist_drawings()
            dc = ws.drawings.get_drawing(d.drawing_id)
            meta = dict(dc.metadata or {})
            meta["owner"] = "HLM_LIVE_PREVIEW"
            meta["ownership"] = "HLM_LIVE_PREVIEW"
            meta["hedge_setup_id"] = P5_SETUP
            meta["execution_status"] = "ACTIVE"
            meta["hlm_exchange_order_id"] = "tp-p6-dual"
            meta["hlm_exchange_trigger_price"] = "0.04908"
            dc.metadata = meta
            dc.price = float(chart_px)
            ws.drawings.update_drawing(dc)
            ws.persist_drawings()
            sess = load_real_session(SYMBOL, live_sid, root=exec_root) or {
                "symbol": SYMBOL,
                "live_setup_id": live_sid,
                "real_session_active": True,
            }
            sess["real_session_active"] = True
            omap = dict(sess.get("order_map") or {})
            omap["close-ref-p6"] = {
                "order_id": "tp-p6-dual",
                "drawing_id": d.drawing_id,
                "hedge_action": "hedge_close_25",
                "confirmed_trigger_price": exch_px,
            }
            sess["order_map"] = omap
            save_real_session(sess, root=exec_root)
            sess = load_real_session(SYMBOL, live_sid, root=exec_root) or sess
            meta = dict(dc.metadata or {})
            exch_trig = _canonical_exchange_trigger_for_status_line(
                drawing_id=str(dc.drawing_id),
                meta=meta,
                sess_doc=sess,
            )
            canonical_line = {
                "drawing_id": dc.drawing_id,
                "symbol": SYMBOL,
                "price": float(dc.price),
                "hedge_action": meta.get("hedge_action"),
                "exchange_trigger_price": exch_trig,
                "exchange_order_id": meta.get("hlm_exchange_order_id"),
            }
            rows = list_hedge_lines(ws, symbol=SYMBOL)
            rows = [r for r in rows if r.get("drawing_id") == d.drawing_id]
            if not rows and canonical_line.get("exchange_trigger_price"):
                rows = [
                    {
                        **canonical_line,
                        "action_label": "HEDGE CLOSE 25%",
                        "execution_status": meta.get("execution_status") or "ACTIVE",
                        "overlay_id": f"{dc.drawing_id}:line",
                    }
                ]
            st = hlm_status(ws, symbol=SYMBOL)
            return {
                "ok": True,
                "drawing_id": d.drawing_id,
                "status_lines": rows,
                "canonical_line": canonical_line,
                "hlm_mode": st.get("mode"),
                "hlm_status": st,
            }

        if not p6b_original:

            @app.get("/e2e/p6-separation-workflow")
            async def p6_shell_route():
                return HTMLResponse(p6_shell.read_text(encoding="utf-8"))

    @app.get("/e2e/p5-workflow")
    async def p5_shell():
        return HTMLResponse(shell.read_text(encoding="utf-8"))

    @app.get("/e2e/p5a-production-parent-bridge.js")
    async def p5a_bridge_js():
        return HTMLResponse(p5a_bridge.read_text(encoding="utf-8"), media_type="application/javascript")

    static_root = _DASHBOARD_STATIC / "static"
    if static_root.is_dir():
        app.mount("/static", StaticFiles(directory=str(static_root)), name="static")

    @app.get("/api/research/e2e/static-versions")
    async def static_versions():
        pane = static_root / "research_trp" / "pane.html"
        rc = static_root / "js" / "research" / "research_charts.js"
        chart = static_root / "research_trp" / "chart.js"
        def _chart_buster_from_pane() -> str | None:
            if not pane.is_file():
                return None
            import re

            for line in pane.read_text(encoding="utf-8").splitlines():
                if "chart.js?v=" in line:
                    m = re.search(r"chart\.js\?v=([a-zA-Z0-9_-]+)", line)
                    if m:
                        return m.group(1)
            return None

        rc_html = _DASHBOARD_STATIC / "templates" / "research_charts.html"
        if not rc_html.is_file():
            rc_html = static_root / "js" / "research" / "research_charts.html"
        rc_buster = None
        if rc_html.is_file():
            import re

            m = re.search(
                r"research_charts\.js\?v=([a-zA-Z0-9_-]+)",
                rc_html.read_text(encoding="utf-8")[:8000],
            )
            rc_buster = m.group(1) if m else None

        return {
            "ok": True,
            "code_root": str(_CODE_ROOT),
            "git_head": os.environ.get("HLM_P5_GIT_HEAD"),
            "pane_chart_js_cache_buster": _chart_buster_from_pane(),
            "research_charts_js_cache_buster": rc_buster,
        }

    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
