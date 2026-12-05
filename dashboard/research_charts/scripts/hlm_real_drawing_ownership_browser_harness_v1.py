#!/usr/bin/env python3
"""E2E harness — stale HLM_REAL hedge drawing repair + parent/pane prepared drag."""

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

from hlm_p1hegb_browser_e2e_harness_v1 import _DOGE, _configure_env  # noqa: E402

DRAG_TRACE: list[dict[str, Any]] = []


def _install_fake_exchange():
    from fixed_cycle_hedge_bot.order_manager import BybitOrderManager, OrderPayload

    class OwnershipE2EFakeOM(BybitOrderManager):
        def __init__(self) -> None:
            super().__init__("", "")
            self._open: list[dict] = []
            self._history: list[dict] = []
            self._next = 3000

        def place_limit_order(self, payload: OrderPayload):
            self._next += 1
            body = json.loads(payload.to_json())
            row = {
                "orderId": f"e2e-hedge-{self._next}",
                "orderLinkId": str(body.get("orderLinkId") or ""),
                "orderStatus": "Untriggered",
                "triggerPrice": str(body.get("triggerPrice") or "0.04557"),
                "symbol": "DOGEUSDT",
            }
            self._open.append(row)
            return {"retCode": 0, "result": {"orderId": row["orderId"]}}

        def fetch_open_orders(self, symbol, category="linear"):
            return list(self._open)

        def fetch_open_orders_direct(self, symbol, timeout=5, order_filter=None):
            return [{"info": dict(r)} for r in self._open]

        def fetch_positions(self, symbol, category="linear"):
            return []

        def fetch_positions_direct(self, symbol, timeout=5):
            return []

        def fetch_order_history(self, symbol, category="linear", order_id=None, order_link_id=None, limit=20):
            rows = list(self._history)
            if not rows and order_id:
                rows = [
                    {
                        "orderId": order_id,
                        "orderLinkId": order_link_id or "",
                        "orderStatus": "Cancelled",
                        "cumExecQty": "0",
                    }
                ]
            return rows

        def terminalize(self, order_id: str) -> None:
            self._open = [r for r in self._open if str(r.get("orderId")) != str(order_id)]
            self._history.append(
                {"orderId": order_id, "orderStatus": "Cancelled", "cumExecQty": "0", "orderLinkId": ""}
            )

    om = OwnershipE2EFakeOM()
    import research_charts.hlm_bybit_readonly_v1 as ro
    import research_charts.hlm_canonical_order_manager_v1 as cam

    cam.load_canonical_order_manager = lambda **kwargs: om  # type: ignore[assignment]
    ro._load_order_manager = lambda: om  # type: ignore[assignment]
    from research_charts.hlm_live_price_snapshot_v1 import LivePriceSnapshot
    import research_charts.hlm_live_price_snapshot_v1 as snap_mod

    snap_mod.fetch_live_price_snapshot = lambda sym, **kw: LivePriceSnapshot(  # type: ignore[assignment]
        symbol="DOGEUSDT",
        last_price=Decimal("0.056"),
        mark_price=Decimal("0.056"),
        source="ownership_e2e",
        fetched_at=time.time(),
        max_age_sec=30.0,
    )
    import research_charts.hlm_live_preview_drag_v1 as drag_mod

    drag_mod.trigger_block_for_last_price = lambda **kw: None  # type: ignore[assignment]
    return om


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=3215)
    parser.add_argument("--root", type=Path, required=True)
    args = parser.parse_args()
    paths = _configure_env(args.root)
    om = _install_fake_exchange()
    ud = paths["ud"]
    import research_charts.hlm_manual_sim_lab_v1 as lab_mod
    import research_charts.hlm_setup_registry_v1 as reg_mod
    import research_charts.workspace_session as ws_mod
    from fastapi import Body, FastAPI, Query
    from fastapi.responses import HTMLResponse
    from fastapi.staticfiles import StaticFiles
    from research_charts.hlm_hedge_service_v1 import assign_hedge_action
    from research_charts.hlm_instrument_precision_v1 import clear_instrument_cache_for_tests, prime_instrument_cache
    from research_charts.hlm_live_service_v1 import live_drag, live_get, live_prepare
    from research_charts.hlm_live_store_v1 import load_preview, resolve_live_preview_dir, save_preview
    from research_charts.workspace_session import get_workspace, reset_workspace_for_tests

    ws_mod.USER_DATA_DIR = ud
    ws_mod.DRAWINGS_PATH = ud / "drawings.json"
    ws_mod.SETTINGS_PATH = ud / "indicator_settings.json"
    reg_mod._registry_path = lambda: ud / "hlm_symbol_setups.json"
    lab_mod._LAB_DIR_FN = lambda: ud / "sim_lab"
    clear_instrument_cache_for_tests()
    prime_instrument_cache("DOGEUSDT", _DOGE)
    setup = "hlm-dogeusdt-ownership-e2e"
    (ud / "hlm_symbol_setups.json").write_text(json.dumps({"DOGEUSDT": setup}), encoding="utf-8")
    reset_workspace_for_tests()

    app = FastAPI()
    trp = _DASHBOARD_ROOT / "static" / "research_trp"
    app.mount("/static/research_trp", StaticFiles(directory=str(trp)), name="trp")

    @app.get("/api/health")
    async def health():
        return {"ok": True, "e2e": "hlm_real_drawing_ownership"}

    @app.post("/api/research/e2e/seed-stale-hedge-open")
    async def seed_stale(body: dict = Body(default_factory=dict)):
        ws = get_workspace()
        price = float(body.get("price") or 0.04557)
        order_id = str(body.get("order_id") or "stale-hedge-order-1")
        d = ws._trp["make_hline"](symbol="DOGEUSDT", price=price, created_on_timeframe="5m")
        ws.drawings.add_drawing(d)
        meta = {
            "hedge_schema_version": 1,
            "hedge_setup_id": setup,
            "hedge_action": "hedge_open_50",
            "trigger_direction": "down",
            "owner": "HLM_REAL",
            "execution_status": "ACTIVE",
            "armed": True,
            "hlm_exchange_order_id": order_id,
            "hlm_exchange_trigger_price": str(price),
            "hlm_exchange_order_link_id": "h:bb600d70:e2estale",
        }
        updated = ws._trp["dc_replace"](d, metadata=meta)
        ws.drawings.update_drawing(updated)
        ws.persist_drawings()
        om.terminalize(order_id)
        sym = "DOGEUSDT"
        sid = f"{setup}-live"
        prep = live_prepare(
            ws,
            {
                "symbol": sym,
                "planned_long_qty": "400",
                "entry_type": "Limit",
                "limit_price": "0.04591",
            },
        )
        preview = prep.get("preview") or load_preview(sym, sid, root=resolve_live_preview_dir())
        if preview:
            for line in preview.get("action_lines") or []:
                if line.get("hedge_action") == "hedge_open_50":
                    line["sim_drawing_id"] = updated.drawing_id
            save_preview(preview, root=resolve_live_preview_dir())
        return {"ok": True, "drawing_id": updated.drawing_id, "preview_revision": preview.get("revision")}

    @app.post("/api/research/e2e/repair-stale-drawings")
    async def repair_stale():
        from research_charts.hlm_live_drawing_ownership_release_v1 import maybe_repair_stale_real_hedge_drawings
        from research_charts.hlm_live_flat_position_reconcile_v1 import build_flat_reconcile_snapshot
        from research_charts.hlm_live_real_store_v1 import load_real_session, save_real_session

        ws = get_workspace()
        sym, sid = "DOGEUSDT", f"{setup}-live"
        session = load_real_session(sym, sid) or {
            "symbol": sym,
            "live_setup_id": sid,
            "real_session_active": False,
            "order_map": {},
        }
        session["real_session_active"] = False
        session["order_map"] = {}
        save_real_session(session)
        preview = load_preview(sym, sid, root=resolve_live_preview_dir())
        snap = build_flat_reconcile_snapshot(symbol=sym, live_setup_id=sid, session=session)
        out = maybe_repair_stale_real_hedge_drawings(
            ws,
            symbol=sym,
            live_setup_id=sid,
            session=session,
            preview=preview,
            exchange_snapshot=snap,
            open_orders=[],
            executor=om,
        )
        return {"ok": True, "repair": out}

    @app.post("/api/research/e2e/parent-handle-drawing-event")
    async def parent_handle(body: dict = Body(default_factory=dict)):
        from fastapi.responses import JSONResponse

        from research_charts.hlm_hedge_schema_v1 import HlmHedgeValidationError

        ws = get_workspace()
        DRAG_TRACE.append(dict(body))
        oid = str(body.get("overlay_id") or "")
        meta = body.get("metadata") or {}
        live_flags = body.get("live_preview_flags") or {}
        is_exit = oid.startswith("hlm-exit:")
        if body.get("type") == "drag" and not is_exit and live_flags.get("active"):
            sym = str(body.get("symbol") or "DOGEUSDT").upper()
            try:
                out = live_drag(
                    ws,
                    {
                        "symbol": sym,
                        "trigger_price": body.get("price"),
                        "overlay_id": oid,
                        "revision": live_flags.get("revision"),
                        "live_line_ref": meta.get("live_line_ref"),
                        "sim_drawing_id": meta.get("drawing_id"),
                    },
                )
                if out.get("chart_rollback") and out.get("ok") is False:
                    return JSONResponse(out, status_code=400)
                return out
            except HlmHedgeValidationError as exc:
                return JSONResponse(
                    {"ok": False, "chart_rollback": True, "message": str(exc)},
                    status_code=400,
                )
        return ws.handle_event(body)

    @app.get("/api/research/e2e/drag-trace")
    async def drag_trace():
        return {"ok": True, "events": DRAG_TRACE[-20:]}

    @app.get("/api/research/hlm/live/preview")
    async def preview_get(symbol: str = Query(...)):
        ws = get_workspace()
        return live_get({"symbol": symbol}, session=ws)

    @app.get("/api/research/overlays")
    async def overlays(symbol: str = Query(...), timeframe: str = Query("5m")):
        ws = get_workspace()
        sym = symbol.upper()
        return {"success": True, "overlays": ws.composed_overlays(sym, timeframe, [])}

    @app.get("/e2e/parent-prepared-hedge.html")
    async def parent_html():
        return HTMLResponse(
            """<!doctype html><html><body style="margin:0">
<iframe id="pane" src="/static/research_trp/pane.html" style="width:100%;height:640px;border:0"></iframe>
<script>
const liveFlags = { active: true, revision: 0 };
window.addEventListener("message", (ev) => {
  if (!ev.data || ev.data.type !== "drawing_event") return;
  const body = Object.assign({}, ev.data.payload, { live_preview_flags: liveFlags });
  fetch("/api/research/e2e/parent-handle-drawing-event", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  }).then(r => r.json()).then(j => {
    if (j && j.preview && j.preview.revision) liveFlags.revision = j.preview.revision;
    document.getElementById("pane").contentWindow.postMessage({ type: "drag_result", body: j }, "*");
  });
});
const iframe = document.getElementById("pane");
iframe.onload = () => {
  const w = iframe.contentWindow;
  w.bridge = {
    on_drawing_event(blob) {
      const data = typeof blob === "string" ? JSON.parse(blob) : blob;
      window.parent.postMessage({ type: "drawing_event", payload: data }, "*");
    },
  };
  w.__RESEARCH_HLM_LIVE_PREVIEW_ENABLED = true;
  w.__HLM_LIVE_PREVIEW_ACTIVE = true;
  w.__HLM_REAL_SESSION_ACTIVE = false;
};
window.__e2eSetPreviewRevision = (rev) => { liveFlags.revision = rev; };
</script></body></html>"""
        )

    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning")


if __name__ == "__main__":
    main()