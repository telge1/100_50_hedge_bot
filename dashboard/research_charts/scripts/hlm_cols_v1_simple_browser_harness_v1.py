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
    if os.environ.get("HLM_E2E_CANONICAL_CHART_LINES", "").strip() == "1":
        os.environ["HLM_LIVE_PREVIEW_ENABLED"] = "1"
        os.environ["HLM_PARTIAL_TP_NATIVE_AMEND"] = "1"
        os.environ["HLM_REHEDGE_NATIVE_AMEND"] = "1"
        os.environ["HLM_REHEDGE_EXECUTION_ENABLED"] = "1"
        os.environ["HLM_LIVE_USER_REAL_ARMED"] = "1"
        os.environ["HLM_LIVE_REAL_WRITES"] = "1"
        os.environ["HLM_FORBID_LIVE_EXCHANGE_WRITES"] = "0"
        os.environ["HLM_TRADE_COORDINATOR_ENFORCEMENT"] = os.environ.get(
            "HLM_TRADE_COORDINATOR_ENFORCEMENT", "off"
        )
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
            mode = os.environ.get("HLM_E2E_SAFE_RESET_GATE_MODE", "flat").strip().lower()
            if mode == "open_orders":
                return {
                    "ok": False,
                    "blockers": ["exchange:open_orders_present"],
                    "open_orders_count": 1,
                    "real_session_active": False,
                }
            if mode in ("uncertain", "unavailable"):
                return {
                    "ok": False,
                    "blockers": ["exchange:evidence_unavailable"],
                    "open_orders_count": 0,
                    "real_session_active": False,
                }
            if mode == "real_session":
                return {
                    "ok": True,
                    "blockers": [],
                    "long_size": "0",
                    "short_size": "0",
                    "open_orders_count": 0,
                    "real_session_active": True,
                    "actual_exchange_writes": 0,
                }
            return {
                "ok": True,
                "blockers": [],
                "long_size": "0",
                "short_size": "0",
                "open_orders_count": 0,
                "real_session_active": False,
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

    @app.post("/api/research/e2e/patch-drawing-meta")
    async def e2e_patch_drawing_meta(body: dict = Body(default_factory=dict)):
        """Test harness — merge metadata onto a drawing (e.g. stale execution_status)."""
        ws = get_workspace()
        did = str(body.get("drawing_id") or "")
        patch = body.get("metadata") if isinstance(body.get("metadata"), dict) else {}
        if not did or not patch:
            return {"ok": False, "error": "drawing_id_and_metadata_required"}
        drawing = ws.drawings.get_drawing(did)
        if drawing is None:
            return {"ok": False, "error": "drawing_not_found"}
        meta = dict(drawing.metadata or {})
        meta.update(patch)
        updated = ws._trp["dc_replace"](drawing, metadata=meta)
        ws.drawings.update_drawing(updated)
        ws.persist_drawings()
        return {"ok": True, "drawing_id": did, "metadata": meta}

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
        ws = get_workspace()
        return sim_prepare_entry(ws, body)

    @app.post("/api/research/hlm/live/preview/prepare")
    async def preview_prepare(body: dict = Body(default_factory=dict)):
        ws = get_workspace()
        return live_prepare(ws, body)

    from research_charts.hlm_live_service_v1 import live_start, live_validate

    @app.post("/api/research/hlm/live/preview/validate")
    async def preview_validate(body: dict = Body(default_factory=dict)):
        ws = get_workspace()
        return live_validate(body, session=ws)

    @app.post("/api/research/hlm/live/start")
    async def live_start_route(body: dict = Body(default_factory=dict)):
        out = live_start(body)
        exchange_ok = bool(out.get("ok")) and (
            bool(out.get("real_session_active")) or bool(out.get("pending_entry_session_active"))
        )
        return {"success": exchange_ok, "http_ok": True, "exchange_success": exchange_ok, **out}

    preview_drag_http_log: list[dict[str, Any]] = []

    @app.post("/api/research/hlm/live/preview/drag")
    async def preview_drag(body: dict = Body(default_factory=dict)):
        from fastapi.responses import JSONResponse

        from research_charts.hlm_hedge_schema_v1 import HlmHedgeValidationError

        ws = get_workspace()
        preview_drag_http_log.append(
            {
                "ts": time.time(),
                "sim_drawing_id": body.get("sim_drawing_id"),
                "revision": body.get("revision"),
                "trigger_price": body.get("trigger_price"),
            }
        )
        try:
            out = live_drag(ws, body)
        except HlmHedgeValidationError as exc:
            preview_drag_http_log[-1]["ok"] = False
            preview_drag_http_log[-1]["message"] = str(exc)
            return JSONResponse(
                {"ok": False, "chart_rollback": True, "message": str(exc)},
                status_code=400,
            )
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
        from fastapi.responses import JSONResponse

        from research_charts.hlm_hedge_schema_v1 import HlmHedgeValidationError

        ws = get_workspace()
        try:
            return live_safe_reset_setup(ws, body)
        except HlmHedgeValidationError as exc:
            return JSONResponse({"ok": False, "error": str(exc), "blocked": True}, status_code=400)

    @app.post("/api/research/hlm/live/real/chart/assign")
    async def live_real_chart_assign_route(body: dict = Body(default_factory=dict)):
        from research_charts.hlm_live_service_v1 import live_real_chart_assign

        ws = get_workspace()
        return live_real_chart_assign(ws, body)

    def _coerce_canonical_real_exit_drag_body(raw: dict[str, Any]) -> dict[str, Any]:
        """Route promoted REAL re-hedge / partial-TP hline drags to native exit amend handlers."""
        from research_charts.hlm_live_real_chart_order_adapter_v1 import KIND_HEDGE_CLOSE_PARTIAL_TP
        from research_charts.hlm_live_rehedge_gate_v1 import RE_HEDGE_REAL_KIND
        from research_charts.hlm_setup_registry_v1 import setup_id_for_symbol

        body = dict(raw)
        oid = str(body.get("overlay_id") or "")
        if oid.startswith("hlm-exit:"):
            return body
        meta = dict(body.get("metadata") or {})
        action = str(meta.get("hedge_action") or "")
        sym = str(body.get("symbol") or "DOGEUSDT").upper()
        setup = (
            os.environ.get("HLM_E2E_REGISTRY_SETUP", "").strip()
            or str(setup_id_for_symbol(sym) or "")
            or ""
        ).replace("-live", "")
        if not setup:
            return body
        exit_kind: str | None = None
        if action == "re_hedge_50" and (
            str(meta.get("hlm_exit_kind") or "") == RE_HEDGE_REAL_KIND
            or str(meta.get("hlm_exchange_order_id") or meta.get("exchange_order_id") or "").strip()
        ):
            exit_kind = RE_HEDGE_REAL_KIND
        elif action == "hedge_close_25" and (
            str(meta.get("hlm_exit_kind") or "") == KIND_HEDGE_CLOSE_PARTIAL_TP
            or str(meta.get("hlm_exchange_order_id") or meta.get("exchange_order_id") or "").strip()
        ):
            exit_kind = KIND_HEDGE_CLOSE_PARTIAL_TP
        if not exit_kind:
            return body
        body["overlay_id"] = f"hlm-exit:{setup}:{exit_kind}"
        body["metadata"] = {
            **meta,
            "hlm_exit_kind": exit_kind,
            "hedge_action": action,
            "order_id": meta.get("order_id")
            or meta.get("hlm_exchange_order_id")
            or meta.get("exchange_order_id"),
        }
        return body

    @app.post("/api/research/e2e/parent-handle-drawing-event")
    async def parent_handle_drawing_event(body: dict = Body(default_factory=dict)):
        from fastapi.responses import JSONResponse

        from research_charts.hlm_hedge_schema_v1 import HlmHedgeValidationError

        ws = get_workspace()
        drag_trace.append(dict(body))
        ev_type = str(body.get("type") or "")
        if ev_type in ("drag_move", "drag_start"):
            return {"ok": True, "local_only": True}
        if ev_type == "drag":
            body = _coerce_canonical_real_exit_drag_body(body)
        oid = str(body.get("overlay_id") or "")
        meta = body.get("metadata") or {}
        live_flags = body.get("live_preview_flags") or {}
        is_exit = oid.startswith("hlm-exit:")
        if ev_type == "drag" and is_exit:
            from research_charts.hlm_exit_service_v1 import handle_exit_chart_event

            out = handle_exit_chart_event(ws, body)
            drag_handler_results.append(out if isinstance(out, dict) else {"raw": out})
            return out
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

    @app.post("/api/research/e2e/seed-canonical-p1hfg-exits")
    async def seed_canonical_p1hfg(body: dict = Body(default_factory=dict)):
        """REAL-shaped post-fill session: partial TP overlay + promoted re-hedge drawing."""
        from fastapi.responses import JSONResponse

        try:
            return _seed_canonical_p1hfg_impl(body, paths, om)
        except Exception as exc:
            return JSONResponse({"ok": False, "error": str(exc)[:240]}, status_code=500)

    def _seed_canonical_p1hfg_impl(body: dict, paths: dict, om: Any) -> dict:
        from research_charts.hlm_hedge_schema_v1 import EXECUTION_STATUS_ACTIVE, EXECUTION_STATUS_FILLED
        from research_charts.hlm_live_real_store_v1 import load_real_session, save_real_session
        from research_charts.hlm_live_real_chart_order_adapter_v1 import (
            KIND_HEDGE_CLOSE_PARTIAL_TP,
            sync_automatic_real_chart_binding,
        )
        from research_charts.hlm_live_rehedge_gate_v1 import RE_HEDGE_REAL_KIND
        from research_charts.hlm_live_store_v1 import load_preview, resolve_live_preview_dir, save_preview

        from research_charts.hlm_hedge_service_v1 import assign_hedge_action

        setup = os.environ.get("HLM_E2E_REGISTRY_SETUP", "hlm-dogeusdt-cols-v1-e2e").strip()
        live_setup_id = f"{setup}-live"
        ws = get_workspace()
        tp_did = str(body.get("tp_drawing_id") or "")
        rh_did = str(body.get("rehedge_drawing_id") or "")
        ho_did = str(body.get("hedge_open_drawing_id") or "")

        def _place_assign(action: str, price: float, direction: str | None = None) -> str:
            ws.set_drawing_tool("hline")
            ws.handle_event(
                {
                    "type": "point",
                    "symbol": "DOGEUSDT",
                    "price": price,
                    "timeframe": "5m",
                }
            )
            pick = None
            for d in ws.drawings.get_drawings("DOGEUSDT", include_hidden=True):
                if d.drawing_type != "hline":
                    continue
                if d.price is not None and abs(float(d.price) - float(price)) < 1e-8:
                    meta = dict(d.metadata or {})
                    if not meta.get("hedge_action"):
                        pick = d
                        break
            if pick is None:
                raise ValueError(f"seed_hline_missing:{action}")
            did = str(pick.drawing_id)
            assign_hedge_action(
                ws,
                drawing_id=did,
                hedge_action=action,
                trigger_direction=direction,
            )
            return did

        if not tp_did:
            tp_did = _place_assign("hedge_close_25", float(body.get("tp_trigger") or 0.04875), "down")
        if not ho_did:
            ho_did = _place_assign("hedge_open_50", float(body.get("hedge_open_trigger") or 0.04885), "down")
        if not rh_did:
            rh_did = _place_assign("re_hedge_50", float(body.get("rehedge_trigger") or 0.04854), "down")
        tp_px = str(body.get("tp_trigger") or "0.04875")
        rh_px = str(body.get("rehedge_trigger") or "0.04854")
        tp_oid = str(body.get("tp_order_id") or "cols-tp-oid-1")
        rh_oid = str(body.get("rehedge_order_id") or "cols-rh-oid-1")
        hedge_oid = str(body.get("hedge_order_id") or "cols-hedge-filled-1")
        tp_ref = str(body.get("tp_live_line_ref") or "ll-tp-canonical")
        rh_ref = str(body.get("rehedge_live_line_ref") or "ll-rh-canonical")
        ho_ref = str(body.get("hedge_open_live_line_ref") or "ll-hedge-canonical")
        om._open.append(
            {
                "orderId": tp_oid,
                "orderStatus": "Untriggered",
                "triggerPrice": tp_px,
                "side": "Buy",
                "orderType": "Market",
                "positionIdx": 2,
                "qty": "125",
                "reduceOnly": True,
                "symbol": "DOGEUSDT",
            }
        )
        om._open.append(
            {
                "orderId": rh_oid,
                "orderStatus": "Untriggered",
                "triggerPrice": rh_px,
                "side": "Sell",
                "orderType": "Market",
                "positionIdx": 2,
                "qty": "125",
                "symbol": "DOGEUSDT",
            }
        )
        preview = load_preview("DOGEUSDT", live_setup_id, root=resolve_live_preview_dir()) or {
            "symbol": "DOGEUSDT",
            "live_setup_id": live_setup_id,
            "hedge_setup_id": setup,
            "action_lines": [],
            "revision": 1,
        }
        lines = list(preview.get("action_lines") or [])
        by_action = {str(r.get("hedge_action") or ""): r for r in lines if isinstance(r, dict)}

        def _ensure_line(action: str, did: str, ref: str, px: str) -> dict[str, Any]:
            row = dict(by_action.get(action) or {})
            row.setdefault("hedge_action", action)
            row["sim_drawing_id"] = did
            row["live_line_ref"] = ref
            row["trigger_direction"] = row.get("trigger_direction") or "down"
            row["trigger_price_exchange"] = px
            row["trigger_price_raw"] = px
            row["ownership"] = "HLM_LIVE_PREVIEW"
            by_action[action] = row
            return row

        tp_line = _ensure_line("hedge_close_25", tp_did, tp_ref, tp_px) if tp_did else by_action.get("hedge_close_25")
        rh_line = _ensure_line("re_hedge_50", rh_did, rh_ref, rh_px) if rh_did else by_action.get("re_hedge_50")
        ho_line = _ensure_line("hedge_open_50", ho_did, ho_ref, "0.04885") if ho_did else by_action.get("hedge_open_50")
        preview["action_lines"] = [by_action[k] for k in ("hedge_close_25", "hedge_open_50", "re_hedge_50") if k in by_action]
        if tp_line and tp_did:
            sync_automatic_real_chart_binding(
                preview=preview,
                line=tp_line,
                resolved={"order_id": tp_oid, "trigger_price": tp_px, "qty": "125"},
                workspace=ws,
                hlm_exit_kind=KIND_HEDGE_CLOSE_PARTIAL_TP,
            )
        if rh_line and rh_did:
            sync_automatic_real_chart_binding(
                preview=preview,
                line=rh_line,
                resolved={"order_id": rh_oid, "trigger_price": rh_px, "qty": "125"},
                workspace=ws,
                hlm_exit_kind=RE_HEDGE_REAL_KIND,
            )
        if ho_line:
            ho_line["exchange_status"] = EXECUTION_STATUS_FILLED
            ho_line["hedge_fill_demoted"] = True
            ho_line["armed"] = False
        preview["revision"] = int(preview.get("revision") or 0) + 3
        save_preview(preview, root=resolve_live_preview_dir())
        session_doc = {
            "symbol": "DOGEUSDT",
            "live_setup_id": live_setup_id,
            "real_session_active": True,
            "entry_order_link_generation": 39,
            "hedge_lifecycle_p1hfg": {
                "hedge_state": "HEDGE_FILLED",
                "tp_state": "TP_ACTIVE",
                "hedge_cum_filled_qty": "250",
                "tp_submitted_qty": "125",
                "tp_ack": True,
                "tp_order_id": tp_oid,
                "rehedge_state": "REHEDGE_ACTIVE",
                "rehedge_order_id": rh_oid,
                "rehedge_submitted_qty": "125",
                "rehedge_submitted_trigger": rh_px,
                "hedge_order_id": hedge_oid,
            },
            "order_map": {
                ho_ref: {
                    "order_id": hedge_oid,
                    "hedge_action": "hedge_open_50",
                    "drawing_id": ho_did,
                    "chart_kind": "hedge_open_real",
                    "confirmed_trigger_price": "0.04885",
                },
                tp_ref: {
                    "order_id": tp_oid,
                    "hedge_action": "hedge_close_25",
                    "drawing_id": tp_did,
                    "chart_kind": KIND_HEDGE_CLOSE_PARTIAL_TP,
                    "confirmed_trigger_price": tp_px,
                    "partial_tp_qty": "125",
                },
                rh_ref: {
                    "order_id": rh_oid,
                    "hedge_action": "re_hedge_50",
                    "drawing_id": rh_did,
                    "chart_kind": RE_HEDGE_REAL_KIND,
                    "confirmed_trigger_price": rh_px,
                    "rehedge_qty": "125",
                },
            },
        }
        if ho_did:
            d = ws.drawings.get_drawing(ho_did)
            meta = dict(d.metadata or {})
            meta["execution_status"] = EXECUTION_STATUS_FILLED
            meta["exchange_status"] = EXECUTION_STATUS_FILLED
            meta["armed"] = False
            updated = ws._trp["dc_replace"](d, metadata=meta)
            ws.drawings.update_drawing(updated)
            ws.persist_drawings()
        save_real_session(session_doc, root=paths["real_exec"])
        from research_charts.hlm_live_partial_tp_overlay_v1 import build_real_partial_tp_overlay

        reloaded = load_real_session("DOGEUSDT", live_setup_id, root=paths["real_exec"])
        prev2 = load_preview("DOGEUSDT", live_setup_id, root=resolve_live_preview_dir())
        tp_ov = build_real_partial_tp_overlay(
            symbol="DOGEUSDT",
            setup_id=live_setup_id,
            session=reloaded or session_doc,
            preview=prev2 or preview,
        )
        ov_test = ws.composed_overlays("DOGEUSDT", "5m", [])
        return {
            "ok": True,
            "live_setup_id": live_setup_id,
            "tp_order_id": tp_oid,
            "rehedge_order_id": rh_oid,
            "preview_revision": preview.get("revision"),
            "real_session_active": bool((reloaded or {}).get("real_session_active")),
            "partial_tp_overlay_built": bool(tp_ov),
            "partial_tp_overlay_id": (tp_ov or {}).get("id"),
            "preview_action_lines": len((prev2 or preview).get("action_lines") or []),
            "composed_overlay_ids": [str(o.get("id") or "") for o in ov_test],
        }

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