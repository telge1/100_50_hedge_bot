#!/usr/bin/env python3
"""Isolated P1HE-GG browser E2E — full prepare/start/drag/cancel cycles (fake exchange)."""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from decimal import Decimal
from pathlib import Path
from typing import Any

_DASHBOARD_ROOT = Path(__file__).resolve().parents[2]
_REPO_ROOT = _DASHBOARD_ROOT.parent
for p in (_REPO_ROOT, _DASHBOARD_ROOT):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

_DOGE = {
    "symbol": "DOGEUSDT",
    "tick_size": "0.00001",
    "qty_step": "1",
    "min_order_qty": "1",
    "price_scale": 5,
}


def _configure_env(root: Path) -> dict[str, Path]:
    root = root.resolve()
    ud = root / "ud"
    preview = root / "hlm_live_preview_v1"
    real_exec = root / "hlm_live_real_exec_v1"
    audit = root / "hlm_live_real_audit_v1"
    drag_audit = root / "hlm_entry_drag_audit_v1"
    sim = root / "hlm_sim_prod_v1"
    for p in (ud, preview, real_exec, audit, drag_audit, sim, sim / "sim_lab", ud / "sim_lab"):
        p.mkdir(parents=True, exist_ok=True)
    os.environ["HLM_TEST_ISOLATION_ROOT"] = str(root)
    os.environ["HLM_TEST_ISOLATION_ACTIVE"] = "1"
    os.environ["HLM_FORBID_LIVE_EXCHANGE_WRITES"] = "1"
    os.environ["HLM_TEST_ALLOW_EXCHANGE_MOCK"] = "1"
    os.environ["HLM_DEV_MODE"] = "1"
    os.environ["HLM_SIM_ENABLED"] = "1"
    os.environ["HLM_LIVE_PREVIEW_ENABLED"] = "1"
    os.environ["HLM_LIVE_READINESS_MOCK"] = "1"
    os.environ["HLM_LIVE_USER_REAL_ARMED"] = "1"
    os.environ["HLM_LIVE_REAL_WRITES"] = "1"
    os.environ["HLM_LIVE_V1_POLICY"] = "1"
    os.environ["HLM_DEV_USER_DATA_DIR"] = str(ud)
    os.environ["HLM_LIVE_PREVIEW_DATA_DIR"] = str(preview)
    os.environ["HLM_LIVE_REAL_EXEC_DATA_DIR"] = str(real_exec)
    os.environ["HLM_LIVE_REAL_AUDIT_DIR"] = str(audit)
    os.environ["HLM_ENTRY_DRAG_AUDIT_DIR"] = str(drag_audit)
    os.environ["HLM_SIM_USER_DATA_DIR"] = str(sim)
    guard = real_exec / "hlm_active_live_symbols.json"
    os.environ["HLM_SYMBOL_GUARD_PATH"] = str(guard)
    for k in ("HLM_AUDIT_READ_ONLY", "HLM_DIAGNOSTIC_READ_ONLY"):
        os.environ.pop(k, None)
    return {"root": root, "ud": ud, "preview": preview, "real_exec": real_exec}


def _install_fake_exchange():
    from fixed_cycle_hedge_bot.order_manager import BybitOrderManager, OrderPayload

    class E2EFakeOM(BybitOrderManager):
        def __init__(self) -> None:
            super().__init__("", "")
            self._open: list[dict] = []
            self._history: list[dict] = []
            self._next_id = 1000
            self.stats = {
                "place_limit": 0,
                "amend": 0,
                "cancel": 0,
                "create_posts": 0,
            }

        def place_limit_order(self, payload: OrderPayload):
            self.stats["place_limit"] += 1
            self._next_id += 1
            body = json.loads(payload.to_json())
            oid = f"e2e-oid-{self._next_id}"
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
            return {"retCode": 0, "result": {"orderId": oid, "orderLinkId": row["orderLinkId"]}}

        def _post(self, path: str, body: str, timeout: int = 10):
            data = json.loads(body)
            if path == "/v5/order/amend":
                self.stats["amend"] += 1
                oid = str(data.get("orderId") or "")
                px = data.get("price")
                for row in self._open:
                    if str(row.get("orderId") or "") == oid and px is not None:
                        row["price"] = str(px)
                        row["updatedTime"] = str(int(time.time() * 1000))
                return {"retCode": 0, "retMsg": "OK", "result": {"orderId": oid}}
            if path == "/v5/order/cancel":
                self.stats["cancel"] += 1
                oid = str(data.get("orderId") or "")
                self._mark_cancelled(oid)
                return {"retCode": 0, "retMsg": "OK", "result": {"orderId": oid}}
            if path == "/v5/order/create":
                self.stats["create_posts"] += 1
            return {"retCode": 0, "retMsg": "OK", "result": {}}

        def _mark_cancelled(self, order_id: str) -> dict[str, Any] | None:
            oid = str(order_id or "").strip()
            if not oid:
                return None
            removed = None
            for i, row in enumerate(self._open):
                if str(row.get("orderId") or "") == oid:
                    removed = self._open.pop(i)
                    break
            if not removed:
                return None
            hist = dict(removed)
            hist["orderStatus"] = "Cancelled"
            hist["leavesQty"] = "0"
            hist["cumExecQty"] = hist.get("cumExecQty") or "0"
            hist["cancelType"] = "CancelByUser"
            self._history.append(hist)
            return hist

        def cancel_order(self, order_id: str, *, symbol: str | None = None, category: str = "linear") -> bool:
            self.stats["cancel"] += 1
            return self._mark_cancelled(str(order_id)) is not None or True

        def fetch_order_history(
            self,
            symbol,
            category="linear",
            order_id=None,
            order_link_id=None,
            limit=20,
        ):
            sym = str(symbol or "").upper()
            out: list[dict] = []
            for row in reversed(self._history):
                if str(row.get("symbol") or sym).upper() != sym:
                    continue
                if order_id and str(row.get("orderId") or "") != str(order_id):
                    continue
                if order_link_id and str(row.get("orderLinkId") or "") != str(order_link_id):
                    continue
                out.append(dict(row))
                if len(out) >= int(limit or 20):
                    break
            return out

        def external_cancel_first_open(self) -> dict[str, Any] | None:
            """Simulate user cancel on exchange UI (no HLM API)."""
            if not self._open:
                return None
            row = dict(self._open[0])
            return self._mark_cancelled(str(row.get("orderId") or ""))

        def partial_fill_entry(self, *, fill_qty: str = "100") -> dict[str, Any] | None:
            if not self._open:
                return None
            row = self._open[0]
            qty = Decimal(str(row.get("qty") or "0"))
            filled = Decimal(str(fill_qty))
            if filled >= qty:
                return None
            row["cumExecQty"] = str(filled)
            row["leavesQty"] = str(qty - filled)
            row["orderStatus"] = "PartiallyFilled"
            return dict(row)

        def fetch_open_orders(self, symbol, category="linear"):
            sym = str(symbol or "").upper()
            return [dict(r) for r in self._open if str(r.get("symbol") or sym).upper() == sym]

        def fetch_open_orders_direct(self, symbol, timeout=5, order_filter=None):
            return [{"info": dict(r)} for r in self.fetch_open_orders(symbol)]

        def fetch_positions(self, symbol, category="linear"):
            return []

        def fetch_positions_direct(self, symbol, timeout=5):
            return []

    om = E2EFakeOM()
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
            source="e2e",
            fetched_at=time.time(),
        )

    import research_charts.hlm_limit_amend_quotes_v1 as quotes_mod
    import research_charts.hlm_live_entry_amend_v1 as amend_mod

    quotes_mod.fetch_limit_amend_quote_snapshot = _fresh_quotes  # type: ignore[assignment]
    amend_mod.fetch_limit_amend_quote_snapshot = _fresh_quotes  # type: ignore[assignment]

    def _fetch_open_orders_e2e(symbol: str) -> dict[str, Any]:
        sym = str(symbol or "").upper()
        orders = []
        for row in om._open:
            if str(row.get("symbol") or sym).upper() != sym:
                continue
            orders.append(
                {
                    "orderId": str(row.get("orderId") or ""),
                    "orderLinkId": str(row.get("orderLinkId") or ""),
                    "symbol": sym,
                    "side": str(row.get("side") or ""),
                    "positionIdx": int(row.get("positionIdx") or 1),
                    "orderStatus": str(row.get("orderStatus") or "New"),
                    "orderType": str(row.get("orderType") or "Limit"),
                    "price": row.get("price"),
                    "qty": str(row.get("qty") or ""),
                    "cumExecQty": str(row.get("cumExecQty") or "0"),
                    "leavesQty": str(row.get("leavesQty") or row.get("qty") or "0"),
                    "updatedTime": row.get("updatedTime"),
                }
            )
        return {"ok": True, "symbol": sym, "orders": orders, "order_writes_disabled": True}

    ro.fetch_open_orders = _fetch_open_orders_e2e  # type: ignore[assignment]
    return om


def _entry_overlays(ws, sym: str) -> list[dict[str, Any]]:
    from research_charts.hlm_hedge_service_v1 import hlm_status
    from research_charts.hlm_live_entry_overlay_v1 import append_real_limit_entry_overlay
    from research_charts.hlm_sim_overlays_v1 import build_manual_lab_chart_overlays

    st = hlm_status(ws, symbol=sym)
    rows = build_manual_lab_chart_overlays(st)
    return append_real_limit_entry_overlay(rows, symbol=sym, workspace=ws)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=3198)
    parser.add_argument("--root", type=Path, required=True)
    args = parser.parse_args()
    paths = _configure_env(args.root)
    om = _install_fake_exchange()

    import research_charts.hlm_manual_sim_lab_v1 as lab_mod
    import research_charts.hlm_setup_registry_v1 as reg_mod
    import research_charts.workspace_session as ws_mod
    from research_charts.hlm_entry_drag_frontend_audit_v1 import ingest_frontend_drag_audit
    from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache
    from research_charts.hlm_live_service_v1 import live_prepare, live_start, live_validate
    from research_charts.hlm_manual_sim_service_v1 import sim_entry_cancel, sim_prepare_entry, sim_reset
    from research_charts.hlm_live_service_v1 import live_real_line_cancel, live_real_state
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
    setup = "hlm-dogeusdt-p1hegi-e2e"
    (ud / "hlm_symbol_setups.json").write_text(
        json.dumps({"DOGEUSDT": setup}),
        encoding="utf-8",
    )
    reset_workspace_for_tests()

    import research_charts.hlm_live_finalize_v1 as fin_mod

    def _e2e_finalize(session, preview, body, mode, **kwargs):
        if preview is not None and (preview.get("sync_state") or {}).get("status") not in ("SYNCED",):
            preview["sync_state"] = {"status": "SYNCED", "reasons": []}
        return {"ok": True, "mode": str(mode), "e2e": True}

    fin_mod.finalize_preview_from_session = _e2e_finalize  # type: ignore[assignment]

    from fastapi import Body, FastAPI, Query
    from fastapi.staticfiles import StaticFiles
    from research_charts.hlm_live_service_v1 import live_real_entry_amend

    app = FastAPI()

    @app.get("/api/health")
    async def health():
        return {"ok": True, "e2e": "p1hegi", "exchange_stats": om.stats, "open_orders": len(om._open)}

    @app.get("/api/research/e2e/exchange")
    async def e2e_exchange():
        row = om._open[0] if om._open else {}
        return {"ok": True, "stats": om.stats, "order": row}

    @app.post("/api/research/hlm/sim/entry/prepare")
    async def sim_prepare(body: dict = Body(default_factory=dict)):
        ws = get_workspace()
        return sim_prepare_entry(ws, body)

    @app.post("/api/research/hlm/sim/entry/cancel")
    async def sim_cancel(body: dict = Body(default_factory=dict)):
        ws = get_workspace()
        return sim_entry_cancel(ws, body)

    @app.post("/api/research/hlm/sim/reset")
    async def sim_reset_route(body: dict = Body(default_factory=dict)):
        ws = get_workspace()
        sym = str(body.get("symbol") or "DOGEUSDT").upper()
        return sim_reset(ws, sym, confirmed=bool(body.get("confirm")))

    @app.post("/api/research/hlm/live/real/line/cancel")
    async def real_line_cancel(body: dict = Body(default_factory=dict)):
        return live_real_line_cancel(body)

    @app.post("/api/research/hlm/live/real/state")
    async def real_state(body: dict = Body(default_factory=dict)):
        import asyncio
        import os

        delay_ms = float(os.environ.get("P1HEGI_SLOW_STATE_MS", "350") or "0")
        if delay_ms > 0 and (body.get("full_state") or body.get("reconcile")):
            await asyncio.sleep(delay_ms / 1000.0)
        return live_real_state(body)

    @app.post("/api/research/e2e/external-cancel")
    async def e2e_external_cancel():
        row = om.external_cancel_first_open()
        return {"ok": row is not None, "cancelled": row}

    @app.post("/api/research/e2e/partial-fill-entry")
    async def e2e_partial_fill(body: dict = Body(default_factory=dict)):
        row = om.partial_fill_entry(fill_qty=str(body.get("fill_qty") or "100"))
        return {"ok": row is not None, "order": row}

    @app.post("/api/research/drawings/event")
    async def drawings_event(body: dict = Body(default_factory=dict)):
        ws = get_workspace()
        return ws.handle_event(body)

    @app.post("/api/research/hlm/live/preview/prepare")
    async def preview_prepare(body: dict = Body(default_factory=dict)):
        ws = get_workspace()
        return live_prepare(ws, body)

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

    @app.get("/api/research/overlays")
    async def overlays(symbol: str = Query(...), timeframe: str = Query("5m")):
        ws = get_workspace()
        sym = str(symbol).upper()
        return {
            "success": True,
            "symbol": sym,
            "timeframe": timeframe,
            "overlays": _entry_overlays(ws, sym),
        }

    @app.post("/api/research/hlm/live/real/entry/amend")
    async def entry_amend(body: dict = Body(default_factory=dict)):
        return live_real_entry_amend(body)

    @app.post("/api/research/hlm/entry/drag/frontend-audit")
    async def frontend_audit(body: dict = Body(default_factory=dict)):
        return ingest_frontend_drag_audit(body)

    static_root = _DASHBOARD_ROOT / "static"
    if static_root.is_dir():
        app.mount("/static", StaticFiles(directory=str(static_root)), name="static")

    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning")


if __name__ == "__main__":
    main()