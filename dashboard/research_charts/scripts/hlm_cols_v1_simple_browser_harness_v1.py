#!/usr/bin/env python3
"""COLS V1 isolated harness — hline, assign, preview drag, native hedge amend (fake OM)."""

from __future__ import annotations

import argparse
import json
import os
import time
from decimal import Decimal
from pathlib import Path
from typing import Any

import sys

_DASHBOARD_ROOT = Path(__file__).resolve().parents[2]
_REPO_ROOT = _DASHBOARD_ROOT.parent
for p in (_REPO_ROOT, _DASHBOARD_ROOT):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

_SCRIPTS = Path(__file__).resolve().parent
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

from hlm_p1hegb_browser_e2e_harness_v1 import _DOGE, _configure_env  # noqa: E402

DASH_ROOT = _DASHBOARD_ROOT


def _install_cols_fake_exchange():
    from fixed_cycle_hedge_bot.order_manager import BybitOrderManager, OrderPayload

    class ColsFakeOM(BybitOrderManager):
        def __init__(self) -> None:
            super().__init__("", "")
            self._open: list[dict] = []
            self._next_id = 2000
            self.stats = {"place_limit": 0, "amend": 0, "cancel": 0, "create_posts": 0}

        def place_limit_order(self, payload: OrderPayload):
            self.stats["place_limit"] += 1
            self._next_id += 1
            body = json.loads(payload.to_json())
            oid = f"cols-oid-{self._next_id}"
            row = {
                "orderId": oid,
                "orderLinkId": str(body.get("orderLinkId") or ""),
                "orderStatus": "New",
                "side": body.get("side") or "Buy",
                "orderType": "Limit",
                "positionIdx": int(body.get("positionIdx") or 1),
                "price": str(body.get("price") or ""),
                "qty": str(body.get("qty") or ""),
                "leavesQty": str(body.get("qty") or ""),
                "cumExecQty": "0",
                "symbol": str(body.get("symbol") or "DOGEUSDT").upper(),
                "updatedTime": str(int(time.time() * 1000)),
            }
            self._open.append(row)
            return {"retCode": 0, "result": {"orderId": oid}}

        def _post(self, path: str, body: str, timeout: int = 10):
            data = json.loads(body)
            if path == "/v5/order/amend":
                self.stats["amend"] += 1
                oid = str(data.get("orderId") or "")
                for row in self._open:
                    if str(row.get("orderId") or "") != oid:
                        continue
                    if data.get("price") is not None:
                        row["price"] = str(data["price"])
                    if data.get("triggerPrice") is not None:
                        row["triggerPrice"] = str(data["triggerPrice"])
                        row["orderType"] = row.get("orderType") or "Market"
                    row["updatedTime"] = str(int(time.time() * 1000))
                return {"retCode": 0, "retMsg": "OK", "result": {"orderId": oid}}
            if path == "/v5/order/cancel":
                self.stats["cancel"] += 1
                return {"retCode": 0, "retMsg": "OK", "result": {}}
            if path == "/v5/order/create":
                self.stats["create_posts"] += 1
                self._next_id += 1
                oid = f"cols-cond-{self._next_id}"
                tp = data.get("triggerPrice")
                row = {
                    "orderId": oid,
                    "orderLinkId": str(data.get("orderLinkId") or ""),
                    "orderStatus": "Untriggered",
                    "side": data.get("side") or "Sell",
                    "orderType": "Market",
                    "triggerPrice": str(tp or ""),
                    "positionIdx": int(data.get("positionIdx") or 2),
                    "qty": str(data.get("qty") or "100"),
                    "symbol": str(data.get("symbol") or "DOGEUSDT").upper(),
                    "updatedTime": str(int(time.time() * 1000)),
                }
                self._open.append(row)
                return {"retCode": 0, "retMsg": "OK", "result": {"orderId": oid}}
            return {"retCode": 0, "retMsg": "OK", "result": {}}

        def fetch_open_orders(self, symbol, category="linear"):
            sym = str(symbol or "").upper()
            return [dict(r) for r in self._open if str(r.get("symbol") or sym).upper() == sym]

        def fetch_open_orders_direct(self, symbol, timeout=5, order_filter=None):
            return [{"info": dict(r)} for r in self.fetch_open_orders(symbol)]

        def fetch_positions(self, symbol, category="linear"):
            return []

        def fetch_positions_direct(self, symbol, timeout=5):
            return []

        def seed_hedge_conditional(self, *, order_id: str, trigger: str) -> None:
            self._open.append(
                {
                    "orderId": order_id,
                    "orderStatus": "Untriggered",
                    "triggerPrice": trigger,
                    "side": "Sell",
                    "orderType": "Market",
                    "positionIdx": 2,
                    "qty": "100",
                    "symbol": "DOGEUSDT",
                }
            )

    om = ColsFakeOM()
    import research_charts.hlm_bybit_readonly_v1 as ro
    import research_charts.hlm_canonical_order_manager_v1 as cam
    from research_charts.hlm_limit_amend_quotes_v1 import LimitAmendQuoteSnapshot

    cam.load_canonical_order_manager = lambda **kwargs: om  # type: ignore[assignment]
    ro._load_order_manager = lambda: om  # type: ignore[assignment]

    def _fresh_quotes(sym, order_manager=None, max_age_sec=2.0):
        return LimitAmendQuoteSnapshot(
            symbol="DOGEUSDT",
            best_bid=Decimal("0.050"),
            best_ask=Decimal("0.060"),
            last_price=Decimal("0.055"),
            source="cols_e2e",
            fetched_at=time.time(),
        )

    import research_charts.hlm_limit_amend_quotes_v1 as quotes_mod
    import research_charts.hlm_live_entry_amend_v1 as amend_mod

    quotes_mod.fetch_limit_amend_quote_snapshot = _fresh_quotes  # type: ignore[assignment]
    amend_mod.fetch_limit_amend_quote_snapshot = _fresh_quotes  # type: ignore[assignment]

    import research_charts.hlm_live_hedge_stop_amend_v1 as hedge_amend_mod
    import research_charts.hlm_live_price_snapshot_v1 as snap_mod
    from research_charts.hlm_live_price_snapshot_v1 import LivePriceSnapshot

    def _cols_live_prices(symbol: str, **kwargs):
        return LivePriceSnapshot(
            symbol=str(symbol or "DOGEUSDT").upper(),
            last_price=Decimal("0.05600"),
            mark_price=Decimal("0.05600"),
            source="cols_e2e",
            fetched_at=time.time(),
            max_age_sec=30.0,
        )

    snap_mod.fetch_live_price_snapshot = _cols_live_prices  # type: ignore[assignment]
    hedge_amend_mod.fetch_live_price_snapshot = _cols_live_prices  # type: ignore[assignment]
    return om


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=3200)
    parser.add_argument("--root", type=Path, required=True)
    args = parser.parse_args()
    paths = _configure_env(args.root)
    os.environ["HLM_HEDGE_STOP_NATIVE_AMEND"] = os.environ.get("HLM_HEDGE_STOP_NATIVE_AMEND", "1")
    os.environ.setdefault("HLM_FORBID_LIVE_EXCHANGE_WRITES", "1")
    os.environ.setdefault("HLM_TEST_ALLOW_EXCHANGE_MOCK", "1")
    om = _install_cols_fake_exchange()

    import research_charts.hlm_manual_sim_lab_v1 as lab_mod
    import research_charts.hlm_setup_registry_v1 as reg_mod
    import research_charts.workspace_session as ws_mod
    from fastapi import Body, FastAPI, Query
    from fastapi.staticfiles import StaticFiles
    from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache
    from research_charts.hlm_live_service_v1 import live_drag, live_get, live_prepare, live_real_hedge_stop_amend, live_safe_reset_setup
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
    prime_instrument_cache("DOGEUSDT", _DOGE)
    reg_path = ud / "hlm_symbol_setups.json"
    if not reg_path.is_file():
        setup = os.environ.get("HLM_E2E_REGISTRY_SETUP", "hlm-dogeusdt-cols-v1-e2e").strip()
        reg_path.write_text(json.dumps({"DOGEUSDT": setup}), encoding="utf-8")
    reset_workspace_for_tests()
    if os.environ.get("HLM_E2E_SAFE_RESET", "").strip() == "1":
        import research_charts.hlm_safe_reset_setup_v1 as _safe_reset_mod

        def _e2e_flat_gate(**_kwargs: Any) -> dict[str, Any]:
            return {
                "ok": True,
                "blockers": [],
                "long_size": "0",
                "short_size": "0",
                "open_orders_count": 0,
                "actual_exchange_writes": 0,
            }

        _safe_reset_mod.assess_safe_reset_flat_gate = _e2e_flat_gate  # type: ignore[assignment]
    drag_events: list[dict[str, Any]] = []
    drag_handler_results: list[dict[str, Any]] = []
    drag_trace: list[dict[str, Any]] = []

    app = FastAPI()

    @app.get("/api/health")
    async def health():
        return {"ok": True, "e2e": "cols_v1", "exchange_stats": om.stats}

    @app.post("/api/research/drawings/tool")
    async def drawings_tool(body: dict = Body(default_factory=dict)):
        ws = get_workspace()
        return ws.set_drawing_tool(str(body.get("tool") or "hline"))

    @app.post("/api/research/drawings/event")
    async def drawings_event(body: dict = Body(default_factory=dict)):
        ws = get_workspace()
        if str(body.get("type") or "") == "drag":
            drag_events.append(dict(body))
        result = ws.handle_event(body)
        if str(body.get("type") or "") == "drag":
            drag_handler_results.append(result if isinstance(result, dict) else {"raw": result})
        return result

    @app.get("/api/research/overlays")
    async def overlays(symbol: str = Query(...), timeframe: str = Query("5m")):
        ws = get_workspace()
        sym = str(symbol or "").upper()
        return {
            "success": True,
            "symbol": sym,
            "timeframe": timeframe,
            "overlays": ws.composed_overlays(sym, timeframe, []),
        }

    @app.get("/api/research/e2e/drag-events")
    async def drag_events_route():
        return {"ok": True, "events": drag_events[-20:]}

    @app.get("/api/research/e2e/last-drag-handler")
    async def last_drag_handler_route():
        return {"ok": True, "result": drag_handler_results[-1] if drag_handler_results else None}

    @app.post("/api/research/e2e/tag-hedge-setup")
    async def e2e_tag_hedge_setup(body: dict = Body(default_factory=dict)):
        """Test harness — set hedge_setup_id on an assigned hedge hline."""
        ws = get_workspace()
        did = str(body.get("drawing_id") or "")
        setup = str(body.get("hedge_setup_id") or "")
        if not did or not setup:
            return {"ok": False, "error": "drawing_id_and_hedge_setup_id_required"}
        drawing = ws.drawings.get_drawing(did)
        if drawing is None:
            return {"ok": False, "error": "drawing_not_found"}
        meta = dict(drawing.metadata or {})
        meta["hedge_setup_id"] = setup
        updated = ws._trp["dc_replace"](drawing, metadata=meta)
        ws.drawings.update_drawing(updated)
        ws.persist_drawings()
        return {"ok": True, "drawing_id": did, "hedge_setup_id": setup}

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
        )

    @app.post("/api/research/hlm/sim/entry/prepare")
    async def sim_prepare(body: dict = Body(default_factory=dict)):
        ws = get_workspace()
        return sim_prepare_entry(ws, body)

    @app.post("/api/research/hlm/live/preview/prepare")
    async def preview_prepare(body: dict = Body(default_factory=dict)):
        ws = get_workspace()
        return live_prepare(ws, body)

    preview_drag_http_log: list[dict[str, Any]] = []

    @app.post("/api/research/hlm/live/preview/drag")
    async def preview_drag(body: dict = Body(default_factory=dict)):
        from fastapi.responses import JSONResponse

        ws = get_workspace()
        preview_drag_http_log.append(
            {
                "ts": time.time(),
                "sim_drawing_id": body.get("sim_drawing_id"),
                "revision": body.get("revision"),
                "trigger_price": body.get("trigger_price"),
            }
        )
        out = live_drag(ws, body)
        preview_drag_http_log[-1]["ok"] = bool(out.get("ok"))
        preview_drag_http_log[-1]["hedge_action"] = str(
            (out.get("chart_line_unified") or {}).get("hedge_action")
            or (out.get("updated_line") or {}).get("hedge_action")
            or ""
        )
        if out.get("chart_rollback") and out.get("ok") is False:
            preview_drag_http_log[-1]["chart_rollback"] = True
            preview_drag_http_log[-1]["message"] = out.get("message") or out.get("error")
            return JSONResponse(out, status_code=400)
        return out

    @app.post("/api/research/e2e/reset-preview-drag-log")
    async def reset_preview_drag_log():
        preview_drag_http_log.clear()
        return {"ok": True}

    @app.get("/api/research/e2e/preview-drag-log")
    async def get_preview_drag_log():
        return {"ok": True, "log": preview_drag_http_log[-80:], "count": len(preview_drag_http_log)}

    @app.get("/api/research/hlm/live/preview")
    async def preview_get(symbol: str, finalize: str = "light"):
        ws = get_workspace()
        return live_get({"symbol": symbol, "finalize": finalize}, session=ws)

    @app.post("/api/research/hlm/live/preview/sync")
    async def preview_sync(body: dict = Body(default_factory=dict)):
        ws = get_workspace()
        from research_charts.hlm_live_service_v1 import live_preview_sync

        return live_preview_sync(body, session=ws)

    @app.post("/api/research/hlm/live/preview/safe-reset-setup")
    async def preview_safe_reset(body: dict = Body(default_factory=dict)):
        ws = get_workspace()
        return live_safe_reset_setup(ws, body)

    @app.post("/api/research/hlm/live/real/chart/assign")
    async def live_real_chart_assign_route(body: dict = Body(default_factory=dict)):
        from research_charts.hlm_live_service_v1 import live_real_chart_assign

        ws = get_workspace()
        return live_real_chart_assign(ws, body)

    @app.post("/api/research/e2e/parent-handle-drawing-event")
    async def parent_handle_drawing_event(body: dict = Body(default_factory=dict)):
        from fastapi.responses import JSONResponse

        from research_charts.hlm_hedge_schema_v1 import HlmHedgeValidationError

        ws = get_workspace()
        drag_trace.append(dict(body))
        ev_type = str(body.get("type") or "")
        if ev_type in ("drag_move", "drag_start"):
            return {"ok": True, "local_only": True}
        oid = str(body.get("overlay_id") or "")
        meta = body.get("metadata") or {}
        live_flags = body.get("live_preview_flags") or {}
        is_exit = oid.startswith("hlm-exit:")
        if ev_type == "drag" and not is_exit and live_flags.get("active"):
            sym = str(body.get("symbol") or "DOGEUSDT").upper()
            try:
                drag_req = {
                    "symbol": sym,
                    "trigger_price": body.get("price"),
                    "overlay_id": oid,
                    "revision": live_flags.get("revision"),
                    "live_line_ref": meta.get("live_line_ref"),
                    "sim_drawing_id": meta.get("drawing_id"),
                }
                preview_drag_http_log.append(
                    {
                        "ts": time.time(),
                        "via": "parent_handle_drawing_event",
                        **drag_req,
                    }
                )
                out = live_drag(ws, drag_req)
                if preview_drag_http_log:
                    preview_drag_http_log[-1]["ok"] = bool(out.get("ok"))
                    preview_drag_http_log[-1]["hedge_action"] = str(
                        (out.get("chart_line_unified") or {}).get("hedge_action")
                        or (out.get("updated_line") or {}).get("hedge_action")
                        or ""
                    )
                if out.get("chart_rollback") and out.get("ok") is False:
                    if preview_drag_http_log:
                        preview_drag_http_log[-1]["chart_rollback"] = True
                    return JSONResponse(out, status_code=400)
                return out
            except HlmHedgeValidationError as exc:
                return JSONResponse(
                    {"ok": False, "chart_rollback": True, "message": str(exc)},
                    status_code=400,
                )
        return ws.handle_event(body)

    @app.get("/api/research/e2e/drag-trace")
    async def drag_trace_route():
        return {"ok": True, "events": drag_trace[-50:]}

    @app.post("/api/research/hlm/live/real/hedge/stop/amend")
    async def hedge_stop_amend_route(body: dict = Body(default_factory=dict)):
        return live_real_hedge_stop_amend(body)

    @app.post("/api/research/e2e/seed-hedge-order")
    async def seed_hedge(body: dict = Body(default_factory=dict)):
        from research_charts.hlm_live_real_store_v1 import save_real_session
        from research_charts.hlm_live_store_v1 import load_preview, resolve_live_preview_dir, save_preview

        oid = str(body.get("order_id") or "cols-hedge-1")
        tr = str(body.get("trigger_price") or "0.05000")
        live_ref = str(body.get("live_line_ref") or "live-hedge-open-50")
        sim_drawing_id = str(body.get("sim_drawing_id") or "")
        om.seed_hedge_conditional(order_id=oid, trigger=tr)
        preview = load_preview("DOGEUSDT", f"{setup}-live", root=resolve_live_preview_dir()) or {}
        sid = str(preview.get("live_setup_id") or f"{setup}-live")
        for line in preview.get("action_lines") or []:
            if str(line.get("live_line_ref") or "") == live_ref:
                line["exchange_order_id"] = oid
                line["exchange_status"] = "ACTIVE"
                line["trigger_price_exchange"] = tr
                line["trigger_direction"] = "down"
                if sim_drawing_id:
                    line["sim_drawing_id"] = sim_drawing_id
        save_preview(preview, root=resolve_live_preview_dir())
        save_real_session(
            {
                "symbol": "DOGEUSDT",
                "live_setup_id": sid,
                "real_session_active": True,
                "hedge_lifecycle_p1hfg": {
                    "hedge_state": "HEDGE_PENDING_TRIGGER",
                    "hedge_order_id": oid,
                    "hedge_trigger_price": tr,
                },
                "order_map": {
                    live_ref: {
                        "order_id": oid,
                        "confirmed_trigger_price": tr,
                        "chart_kind": "hedge_open_real",
                        "hedge_action": "hedge_open_50",
                        "drawing_id": sim_drawing_id or None,
                    }
                },
            },
            root=paths["real_exec"],
        )
        return {"ok": True, "order_id": oid, "live_setup_id": sid, "stats": om.stats}

    @app.get("/api/research/e2e/exchange-stats")
    async def stats():
        return {"ok": True, "stats": om.stats, "open": om._open}

    @app.get("/api/research/hlm/status")
    async def hlm_status_route(symbol: str = Query(...)):
        from research_charts.hlm_hedge_service_v1 import hlm_status

        ws = get_workspace()
        return hlm_status(ws, symbol=str(symbol or "").upper())

    static_root = DASH_ROOT / "static"
    if static_root.is_dir():
        app.mount("/static", StaticFiles(directory=str(static_root)), name="static")

    if os.environ.get("HLM_E2E_COMPACT_PANEL", "").strip() == "1":
        from fastapi.responses import HTMLResponse

        shell = (
            _REPO_ROOT / "hedge_line_manager_v1" / "tools" / "hlm_compact_trading_panel_e2e_shell.html"
        )

        @app.get("/e2e/compact-panel")
        async def _compact_panel_shell():
            return HTMLResponse(shell.read_text(encoding="utf-8"))

    if os.environ.get("HLM_E2E_OPERATOR_WORKFLOW", "").strip() == "1":
        from fastapi.responses import HTMLResponse

        op_shell = (
            _REPO_ROOT / "hedge_line_manager_v1" / "tools" / "hlm_baseline_operator_workflow_e2e_shell.html"
        )

        @app.get("/e2e/operator-workflow")
        async def _operator_workflow_shell():
            return HTMLResponse(op_shell.read_text(encoding="utf-8"))

    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning")


if __name__ == "__main__":
    main()