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


def _install_cols_transport_guard() -> None:
    if os.environ.get("HLM_V2_E2E_TRANSPORT_GUARD", "1").strip() == "0":
        return
    if os.environ.get("HLM_TEST_ALLOW_REAL_BYBIT_NETWORK", "").strip() == "1":
        return
    import requests

    from research_charts.hlm_test_bybit_network_guard_v1 import _url_targets_bybit

    original = requests.Session.request

    def _guarded(self, method, url, *args, **kwargs):  # type: ignore[no-untyped-def]
        if _url_targets_bybit(str(url)):
            raise RuntimeError(f"e2e_blocked_bybit_transport:{method}:{url}")
        return original(self, method, url, *args, **kwargs)

    requests.Session.request = _guarded  # type: ignore[method-assign]


def _install_cols_fake_exchange():
    from fixed_cycle_hedge_bot.order_manager import BybitOrderManager, OrderPayload

    class ColsFakeOM(BybitOrderManager):
        hlm_test_positions_double = True

        def __init__(self) -> None:
            super().__init__("", "")
            self._open: list[dict] = []
            self._next_id = 2000
            self._long_qty = "0"
            self._short_qty = "0"
            self.stats = {
                "place_limit": 0,
                "place_market": 0,
                "primary_entry_submits": 0,
                "amend": 0,
                "cancel": 0,
                "create_posts": 0,
            }

        def place_limit_order(self, payload: OrderPayload):
            self.stats["place_limit"] += 1
            body = json.loads(payload.to_json())
            link = str(body.get("orderLinkId") or "")
            if link.startswith("hlm-entry:") or "live-entry" in link:
                self.stats["primary_entry_submits"] += 1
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

        def normalize_qty(self, symbol, qty, category="linear"):  # type: ignore[no-untyped-def]
            try:
                return float(qty)
            except (TypeError, ValueError):
                return 0.0

        def place_market_order(
            self,
            *,
            symbol: str,
            side: str,
            qty: float,
            price: float | None,
            position_idx: int,
            category: str = "linear",
            order_link_id: str | None = None,
        ):
            self.stats["place_market"] += 1
            link = str(order_link_id or "")
            if str(side).lower() == "buy" and int(position_idx) == 1:
                self.stats["primary_entry_submits"] += 1
            self._next_id += 1
            sym = str(symbol or "DOGEUSDT").upper()
            q_s = str(qty)
            oid = f"cols-mkt-{self._next_id}"
            row = {
                "orderId": oid,
                "orderLinkId": link,
                "orderStatus": "Filled",
                "side": side,
                "orderType": "Market",
                "positionIdx": int(position_idx),
                "qty": q_s,
                "cumExecQty": q_s,
                "symbol": sym,
                "updatedTime": str(int(time.time() * 1000)),
            }
            self._open.append(row)
            if str(side).lower() == "buy":
                self._long_qty = q_s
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
            sym = str(symbol or "DOGEUSDT").upper()
            out: list[dict] = []
            if Decimal(str(self._long_qty or "0")) > 0:
                out.append(
                    {
                        "symbol": sym,
                        "side": "Buy",
                        "size": str(self._long_qty),
                        "avgPrice": "0.04927",
                        "positionIdx": 1,
                    }
                )
            if Decimal(str(self._short_qty or "0")) > 0:
                out.append(
                    {
                        "symbol": sym,
                        "side": "Sell",
                        "size": str(self._short_qty),
                        "avgPrice": "0.04922",
                        "positionIdx": 2,
                    }
                )
            return out

        def fetch_positions_direct(self, symbol, timeout=5):
            return [{"info": dict(p)} for p in self.fetch_positions(symbol)]

        def reconcile_positions(self, symbol: str):
            sym = str(symbol or "DOGEUSDT").upper()
            out: dict[str, Any] = {"ok": True, "symbol": sym, "long": [], "short": []}
            if Decimal(str(self._long_qty or "0")) > 0:
                out["long"] = [
                    {"size": str(self._long_qty), "symbol": sym, "positionIdx": 1, "avgPrice": "0.04927"}
                ]
            if Decimal(str(self._short_qty or "0")) > 0:
                out["short"] = [
                    {"size": str(self._short_qty), "symbol": sym, "positionIdx": 2, "avgPrice": "0.04922"}
                ]
            return out

        def fetch_positions_read_result(
            self,
            symbol: str | None = None,
            category: str = "linear",
            settle_coin: str | None = None,
        ) -> dict[str, Any]:
            recv = time.time()
            positions = self.fetch_positions(symbol, category=category)
            return {
                "ok": True,
                "transport_status": "success",
                "data_validity": "valid",
                "positions": positions,
                "reason": None,
                "received_timestamp": recv,
                "observation_timestamp": recv,
            }

        def fill_hedge_conditional(self, order_id: str, *, exec_qty: str) -> None:
            oid = str(order_id or "")
            for row in self._open:
                if str(row.get("orderId") or "") == oid:
                    row["orderStatus"] = "Filled"
                    row["cumExecQty"] = str(exec_qty)
                    row["qty"] = str(exec_qty)
                    break
            self._short_qty = str(exec_qty)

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
    import research_charts.hlm_live_preflight_v1 as pf

    def _cols_stub_wallet_balance(account_type: str = "UNIFIED") -> dict[str, Any]:
        return {
            "ok": True,
            "result": {
                "list": [
                    {
                        "coin": [{"coin": "USDT", "availableBalance": "100000"}],
                        "totalAvailableBalance": "100000",
                    }
                ]
            },
        }

    ro.fetch_wallet_balance = _cols_stub_wallet_balance  # type: ignore[assignment]
    pf.fetch_wallet_balance = _cols_stub_wallet_balance  # type: ignore[assignment]

    def _cols_private_read_status() -> dict[str, Any]:
        return {"private_read_enabled": True, "order_execution_disabled": False}

    ro.private_read_status = _cols_private_read_status  # type: ignore[assignment]
    pf.private_read_status = _cols_private_read_status  # type: ignore[assignment]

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


def _cols_enrich_session_after_long_fill(
    sess: dict[str, Any],
    *,
    qty: str,
    live_sid: str,
    symbol: str,
    om: Any,
) -> dict[str, Any]:
    from research_charts.hlm_position_authority_v1 import CONFIRMED_ACTIVE, CONFIRMED_FLAT

    out = dict(sess or {})
    short_q = str(om._short_qty or "0")
    out["open_orders_snapshot_ok"] = True
    out["accounting"] = {"long_qty": str(qty), "short_qty": short_q}
    out["position_authority"] = {
        "source": "cols_e2e_long_fill",
        "data_validity": "valid",
        "freshness": "fresh",
        "long_state": CONFIRMED_ACTIVE,
        "short_state": CONFIRMED_ACTIVE if Decimal(short_q) > 0 else CONFIRMED_FLAT,
        "observed_rest_long_qty": str(qty),
        "observed_rest_short_qty": short_q,
        "current_long_qty": str(qty),
        "current_short_qty": short_q,
        "snapshot_timestamp": time.time(),
        "symbol": str(symbol or "").upper(),
        "live_setup_id": live_sid,
        "trade_generation": int(out.get("trade_generation") or 1),
    }
    return out


def _install_e2e_private_ws_ready_stub() -> None:
    if os.environ.get("HLM_E2E_REAL_START", "").strip() != "1":
        return
    from research_charts.hlm_private_ws_readiness_v1 import patch_readiness
    from research_charts.hlm_worker_status_v1 import utc_now

    now = utc_now()
    patch_readiness(
        {
            "connected": True,
            "authenticated": True,
            "position_subscribed": True,
            "order_subscribed": True,
            "execution_fast_subscribed": True,
            "execution_full_subscribed": True,
            "heartbeat_ok": True,
            "exchange_synced": True,
            "sync_conflict": False,
            "message_queue_overflow_unresolved": False,
            "last_ping_at": now,
            "last_pong_at": now,
            "connection_epoch": 1,
            "heartbeat_evidence_epoch": 1,
            "overall": "READY",
        }
    )


def _install_e2e_real_start_preflight_stub() -> None:
    if os.environ.get("HLM_E2E_REAL_START", "").strip() != "1":
        return
    import research_charts.hlm_live_preflight_v1 as pf_mod

    _orig_build = pf_mod.build_real_preflight

    def _e2e_build_real_preflight(**kwargs: Any) -> dict[str, Any]:
        out = dict(_orig_build(**kwargs))
        out["ok"] = True
        pr = dict(out.get("private_read") or {})
        pr["private_read_enabled"] = True
        out["private_read"] = pr
        checks = dict(out.get("planned_qty_checks") or {})
        checks["ok"] = True
        checks["lifecycle_ok"] = True
        for row in checks.get("checks") or []:
            if isinstance(row, dict):
                row["exchange_ok"] = True
                row["blockers"] = []
        out["planned_qty_checks"] = checks
        return out

    pf_mod.build_real_preflight = _e2e_build_real_preflight  # type: ignore[assignment]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=3200)
    parser.add_argument("--root", type=Path, required=True)
    args = parser.parse_args()
    paths = _configure_env(args.root)
    _install_cols_transport_guard()
    os.environ["HLM_HEDGE_STOP_NATIVE_AMEND"] = os.environ.get("HLM_HEDGE_STOP_NATIVE_AMEND", "1")
    os.environ.setdefault("HLM_FORBID_LIVE_EXCHANGE_WRITES", "1")
    os.environ.setdefault("HLM_TEST_ALLOW_EXCHANGE_MOCK", "1")
    if os.environ.get("HLM_E2E_REAL_START", "").strip() == "1":
        os.environ.setdefault("HLM_HEDGE_EXECUTION_ENABLED", "1")
        os.environ.setdefault("HLM_HEDGE_EXECUTION_SCOPE", "initial_p1hfg")
        os.environ.setdefault("HLM_REHEDGE_EXECUTION_ENABLED", "1")
        os.environ.setdefault("HLM_PARTIAL_TP_NATIVE_AMEND", "1")
        os.environ.setdefault("HLM_REHEDGE_NATIVE_AMEND", "1")
        os.environ.setdefault("HLM_AUTONOMOUS_OBSERVE_ONLY", "0")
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
    _install_e2e_real_start_preflight_stub()
    _install_e2e_private_ws_ready_stub()

    import research_charts.hlm_manual_sim_lab_v1 as lab_mod
    import research_charts.hlm_setup_registry_v1 as reg_mod
    import research_charts.workspace_session as ws_mod
    from fastapi import Body, FastAPI, Query
    from fastapi.staticfiles import StaticFiles
    from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache
    from research_charts.hlm_live_service_v1 import (
        live_drag,
        live_get,
        live_prepare,
        live_real_hedge_stop_amend,
        live_real_state,
        live_safe_reset_setup,
        live_start,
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

    def _e2e_patch_preflight_for_start(preview: dict[str, Any] | None) -> dict[str, Any] | None:
        if os.environ.get("HLM_E2E_REAL_START", "").strip() != "1" or not isinstance(preview, dict):
            return preview
        pre = dict(preview.get("exchange_preflight") or {})
        pre.update(
            {
                "ok": True,
                "planned_qty_exchange_ok": True,
                "planned_qty_lifecycle_ok": True,
                "private_authenticated": True,
            }
        )
        preview["exchange_preflight"] = pre
        return preview

    @app.post("/api/research/hlm/live/preview/sync")
    async def preview_sync(body: dict = Body(default_factory=dict)):
        ws = get_workspace()
        from research_charts.hlm_live_service_v1 import live_preview_sync, validate_preview_doc
        from research_charts.hlm_live_store_v1 import resolve_live_preview_dir, save_preview

        out = live_preview_sync(body, session=ws)
        prev = _e2e_patch_preflight_for_start(out.get("preview"))
        if prev is not None:
            save_preview(prev, root=resolve_live_preview_dir())
            sym = str(prev.get("symbol") or "DOGEUSDT").upper()
            out["preview"] = prev
            out["validation"] = validate_preview_doc(prev, symbol=sym)
            from research_charts.hlm_v2_chart_line_dashboard_integration_v1 import attach_trading_box_v2_payload

            attach_trading_box_v2_payload(out, preview=prev)
        return out

    @app.post("/api/research/hlm/live/preview/safe-reset-setup")
    async def preview_safe_reset(body: dict = Body(default_factory=dict)):
        ws = get_workspace()
        return live_safe_reset_setup(ws, body)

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
        from research_charts.hlm_live_real_store_v1 import load_real_session, save_real_session
        from research_charts.hlm_live_store_v1 import load_preview, resolve_live_preview_dir, save_preview

        oid = str(body.get("order_id") or "cols-hedge-1")
        tr = str(body.get("trigger_price") or "0.05000")
        live_ref = str(body.get("live_line_ref") or "")
        sim_drawing_id = str(body.get("sim_drawing_id") or "")
        om.seed_hedge_conditional(order_id=oid, trigger=tr)
        preview = load_preview("DOGEUSDT", f"{setup}-live", root=resolve_live_preview_dir()) or {}
        sid = str(preview.get("live_setup_id") or f"{setup}-live")
        if not live_ref:
            for line in preview.get("action_lines") or []:
                if str(line.get("hedge_action") or "") == "hedge_open_50":
                    live_ref = str(line.get("live_line_ref") or "")
                    tr = str(line.get("trigger_price_exchange") or line.get("trigger_price") or tr)
                    sim_drawing_id = sim_drawing_id or str(line.get("sim_drawing_id") or line.get("drawing_id") or "")
                    break
        if not live_ref:
            live_ref = "live-hedge-open-50"
        for line in preview.get("action_lines") or []:
            if str(line.get("live_line_ref") or "") == live_ref:
                line["exchange_order_id"] = oid
                line["exchange_status"] = "ACTIVE"
                line["trigger_price_exchange"] = tr
                line["trigger_direction"] = "down"
                if sim_drawing_id:
                    line["sim_drawing_id"] = sim_drawing_id
        save_preview(preview, root=resolve_live_preview_dir())
        prior = load_real_session("DOGEUSDT", sid, root=paths["real_exec"]) or {}
        order_map = dict(prior.get("order_map") or {})
        order_map[live_ref] = {
            "order_id": oid,
            "confirmed_trigger_price": tr,
            "chart_kind": "hedge_open_real",
            "hedge_action": "hedge_open_50",
            "drawing_id": sim_drawing_id or None,
        }
        sess_out = {
            **prior,
            "symbol": "DOGEUSDT",
            "live_setup_id": sid,
            "real_session_active": True,
            "hedge_lifecycle_p1hfg": {
                **dict(prior.get("hedge_lifecycle_p1hfg") or {}),
                "hedge_state": "HEDGE_PENDING_TRIGGER",
                "hedge_order_id": oid,
                "hedge_trigger_price": tr,
            },
            "order_map": order_map,
        }
        save_real_session(sess_out, root=paths["real_exec"])
        return {"ok": True, "order_id": oid, "live_setup_id": sid, "live_line_ref": live_ref, "stats": om.stats}

    @app.get("/api/research/e2e/exchange-stats")
    async def stats():
        return {"ok": True, "stats": om.stats, "open": om._open}

    _operator_preset_state = {
        "preset": os.environ.get("HLM_E2E_OPERATOR_PRESET", "long").strip().lower() or "long"
    }

    def _operator_preset_config(name: str) -> dict[str, Any]:
        key = (name or "long").strip().lower()
        if key == "short":
            return {
                "preset": "short",
                "registry_setup": "hlm-dogeusdt-operator-dev-short",
                "primary_side": "short",
                "limit_price": "0.08000",
                "planned_long_qty": "400",
            }
        return {
            "preset": "long",
            "registry_setup": "hlm-dogeusdt-operator-dev-long",
            "primary_side": "long",
            "limit_price": "0.05589",
            "planned_long_qty": "400",
        }

    def _apply_operator_preset_reset(preset_name: str) -> dict[str, Any]:
        cfg = _operator_preset_config(preset_name)
        os.environ["HLM_E2E_REGISTRY_SETUP"] = cfg["registry_setup"]
        os.environ["HLM_E2E_OPERATOR_PRESET"] = cfg["preset"]
        _operator_preset_state["preset"] = cfg["preset"]
        reg_path.write_text(json.dumps({"DOGEUSDT": cfg["registry_setup"]}), encoding="utf-8")
        for fname in ("drawings.json", "indicator_settings.json", "research_overlay_flags.json"):
            p = ud / fname
            if p.is_file():
                p.unlink()
        for bucket in (paths["preview"], paths["real_exec"], ud / "sim_lab"):
            if bucket.is_dir():
                for fp in bucket.rglob("*"):
                    if fp.is_file():
                        fp.unlink()
        reset_workspace_for_tests()
        om._long_qty = "0"
        om._short_qty = "0"
        om._open.clear()
        for stat_key in list(om.stats.keys()):
            om.stats[stat_key] = 0
        preview_drag_http_log.clear()
        drag_events.clear()
        drag_handler_results.clear()
        drag_trace.clear()
        from research_charts.hlm_live_store_v1 import resolve_live_preview_dir, save_preview

        live_sid = f"{cfg['registry_setup']}-live"
        seed_preview = {
            "symbol": "DOGEUSDT",
            "live_setup_id": live_sid,
            "primary_side": cfg["primary_side"],
            "strategy": {
                "planned_long_qty": cfg["planned_long_qty"],
                "entry_type": "Limit",
                "limit_price": cfg["limit_price"],
                "preparation_mode": "full_hedge",
                "max_hedge_pct": 50,
                "primary_side": cfg["primary_side"],
            },
            "action_lines": [],
            "revision": 1,
        }
        save_preview(seed_preview, root=resolve_live_preview_dir())
        return cfg

    @app.get("/api/research/e2e/status")
    async def e2e_operator_status():
        setup = os.environ.get("HLM_E2E_REGISTRY_SETUP", "").strip()
        cfg = _operator_preset_config(_operator_preset_state.get("preset") or "long")
        return {
            "ok": True,
            "preset": _operator_preset_state.get("preset") or cfg["preset"],
            "registry_setup": setup or cfg["registry_setup"],
            "primary_side": cfg["primary_side"],
            "isolation_root": str(paths["root"]),
            "transport_guard": os.environ.get("HLM_V2_E2E_TRANSPORT_GUARD", "1"),
            "operator_workflow": os.environ.get("HLM_E2E_OPERATOR_WORKFLOW", ""),
            "compact_panel": os.environ.get("HLM_E2E_COMPACT_PANEL", ""),
            "exchange_stats": om.stats,
        }

    @app.post("/api/research/e2e/reset")
    async def e2e_operator_reset(body: dict = Body(default_factory=dict)):
        preset = str(body.get("preset") or body.get("scenario") or _operator_preset_state.get("preset") or "long")
        applied = _apply_operator_preset_reset(preset)
        return {"ok": True, "applied": applied}

    @app.get("/api/research/e2e/transport-guard-probe")
    async def e2e_transport_guard_probe():
        import requests

        url = "https://api.bybit.com/v5/market/time"
        try:
            requests.get(url, timeout=2)
            return {"ok": False, "blocked": False, "reason": "bybit_request_not_blocked"}
        except RuntimeError as exc:
            msg = str(exc)
            if "e2e_blocked_bybit_transport" in msg:
                return {"ok": True, "blocked": True, "reason": msg}
            raise
        except Exception as exc:
            return {"ok": True, "blocked": True, "reason": str(exc)[:200]}

    @app.get("/api/research/hlm/status")
    async def hlm_status_route(symbol: str = Query(...)):
        from research_charts.hlm_hedge_service_v1 import hlm_status

        ws = get_workspace()
        return hlm_status(ws, symbol=str(symbol or "").upper())

    setup_reg = os.environ.get("HLM_E2E_REGISTRY_SETUP", "hlm-dogeusdt-cols-v1-e2e").strip()
    e2e_symbol = "DOGEUSDT"
    e2e_live_sid = f"{setup_reg}-live"
    e2e_exec_root = paths["real_exec"]

    if os.environ.get("HLM_E2E_REAL_START", "").strip() == "1":
        @app.post("/api/research/hlm/live/start")
        async def live_start_route(body: dict = Body(default_factory=dict)):
            out = live_start(body)
            return {"success": bool(out.get("ok")), **out}

        @app.post("/api/research/hlm/live/real/state")
        async def live_real_state_route(body: dict = Body(default_factory=dict)):
            return live_real_state(body)

        @app.post("/api/research/e2e/ws-long-fill")
        async def ws_long_fill(body: dict = Body(default_factory=dict)):
            from research_charts.hlm_autonomous_worker_v1 import reconcile_owned_session, simulate_private_ws_message_for_tests
            from research_charts.hlm_live_deferred_submit_v1 import LIVE_ENTRY_REF
            from research_charts.hlm_live_real_store_v1 import load_real_session

            qty = str(body.get("qty") or "500")
            px = str(body.get("price") or "0.04927")
            om._long_qty = qty
            sess = load_real_session(e2e_symbol, e2e_live_sid, root=e2e_exec_root) or {}
            entry = (sess.get("order_map") or {}).get(LIVE_ENTRY_REF) or {}
            oid = str(entry.get("order_id") or "cols-entry-1")
            link = str(entry.get("order_link_id") or "")
            ws_msg = {
                "topic": "execution.fast.linear",
                "data": [
                    {
                        "symbol": e2e_symbol,
                        "execId": f"cols-long-{int(time.time())}",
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
            simulate_private_ws_message_for_tests(ws_msg)
            hint = {
                "exec_id": ws_msg["data"][0]["execId"],
                "exec_time": ws_msg["data"][0]["execTime"],
                "symbol": e2e_symbol,
                "live_setup_id": e2e_live_sid,
                "confirmed_long_qty": qty,
            }
            rec = reconcile_owned_session(e2e_symbol, e2e_live_sid, wake_hint=hint, exec_root=e2e_exec_root)
            from research_charts.hlm_live_real_store_v1 import save_real_session

            sess2 = load_real_session(e2e_symbol, e2e_live_sid, root=e2e_exec_root) or {}
            sess2 = _cols_enrich_session_after_long_fill(
                sess2, qty=qty, live_sid=e2e_live_sid, symbol=e2e_symbol, om=om
            )
            save_real_session(sess2, root=e2e_exec_root)
            return {"ok": True, "reconcile": rec}

        @app.post("/api/research/e2e/ws-hedge-fill")
        async def ws_hedge_fill(body: dict = Body(default_factory=dict)):
            from research_charts.hlm_autonomous_worker_v1 import enqueue_ws_message
            from research_charts.hlm_live_order_link_v1 import hedge_line_order_link_id
            from research_charts.hlm_live_real_store_v1 import load_real_session

            exec_qty = str(body.get("exec_qty") or "250")
            exec_px = str(body.get("exec_price") or "0.04922")
            sess = load_real_session(e2e_symbol, e2e_live_sid, root=e2e_exec_root) or {}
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
                e2e_live_sid, hedge_ref or "ll-hedge-open", generation=link_gen, hedge_action="hedge_open_50"
            )
            om.fill_hedge_conditional(hedge_oid, exec_qty=exec_qty)
            row = {
                "symbol": e2e_symbol,
                "execId": f"cols-hedge-{int(time.time())}",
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
            return {"ok": True, "hedge_order_id": hedge_oid, "exec_qty": exec_qty}

        @app.post("/api/research/e2e/worker-tick")
        async def worker_tick(body: dict = Body(default_factory=dict)):
            from types import SimpleNamespace

            from research_charts.hlm_bybit_readonly_v1 import fetch_open_orders
            from research_charts.hlm_hedge_execution_v1 import process_p1hfg_tick
            from research_charts.hlm_live_real_session_v1 import HlmLiveRealSession
            from research_charts.hlm_live_real_store_v1 import load_real_session
            from research_charts.hlm_live_real_worker_bridge_v1 import process_real_worker_tick
            from research_charts.hlm_live_store_v1 import load_preview, resolve_live_preview_dir

            hedge_dispatch_only = bool(body.get("hedge_dispatch_only"))
            preview = load_preview(e2e_symbol, e2e_live_sid, root=resolve_live_preview_dir()) or {}
            sess = load_real_session(e2e_symbol, e2e_live_sid, root=e2e_exec_root) or {}
            out = process_real_worker_tick(
                symbol=e2e_symbol,
                live_setup_id=e2e_live_sid,
                setup_id=e2e_live_sid,
                executor=om,
                observe_only=False,
                open_orders=None,
                hedge_dispatch_only=hedge_dispatch_only,
                confirmed_long_qty=Decimal(str(om._long_qty or "0")),
                worker_position_long_qty=Decimal(str(om._long_qty or "0")),
                worker_position_short_qty=Decimal(str(om._short_qty or "0")),
            )
            p1_tick = out.get("p1hfg_hedge_tick") or {}
            if hedge_dispatch_only and not p1_tick.get("hedge_events"):
                oo = fetch_open_orders(e2e_symbol)
                open_list = list((oo or {}).get("orders") or []) if isinstance(oo, dict) else list(oo or [])
                real_sess = HlmLiveRealSession.open(
                    e2e_symbol, e2e_live_sid, preview_root=resolve_live_preview_dir()
                )
                real_sess.executor = om
                out["p1hfg_fallback"] = process_p1hfg_tick(
                    symbol=e2e_symbol,
                    live_setup_id=e2e_live_sid,
                    setup_id=setup_reg,
                    preview=preview,
                    session_doc=sess,
                    accounting=SimpleNamespace(
                        long_qty=Decimal(str(om._long_qty or "0")),
                        short_qty=Decimal(str(om._short_qty or "0")),
                    ),
                    executor=om,
                    open_orders=open_list,
                    open_orders_snapshot_ok=True,
                    fresh_positions_fn=lambda **kw: {"long_qty": om._long_qty, "short_qty": om._short_qty},
                    submit_hedge_fn=lambda live_line_ref: real_sess.submit_line_order(
                        live_line_ref=live_line_ref,
                        body={"readiness_variant": "B"},
                    ),
                )
            return {"ok": True, "worker": out}

        @app.get("/api/research/e2e/session-snapshot")
        async def session_snapshot():
            from research_charts.hlm_live_real_store_v1 import load_real_session

            sess = load_real_session(e2e_symbol, e2e_live_sid, root=e2e_exec_root) or {}
            return {
                "ok": True,
                "order_map": sess.get("order_map") or {},
                "lifecycle": sess.get("hedge_lifecycle_p1hfg") or {},
                "long_qty": om._long_qty,
                "short_qty": om._short_qty,
                "stats": om.stats,
            }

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