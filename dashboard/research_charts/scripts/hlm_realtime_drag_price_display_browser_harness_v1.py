#!/usr/bin/env python3
"""E2E harness — realtime trading-box price display during HLM line drag."""

from __future__ import annotations

import argparse
import json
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
_SEED_OPEN_DRAWING_ID: str | None = None


def _patch_market_last() -> None:
    from research_charts.hlm_live_price_snapshot_v1 import LivePriceSnapshot
    import research_charts.hlm_live_price_snapshot_v1 as snap_mod

    snap_mod.fetch_live_price_snapshot = lambda sym, **kw: LivePriceSnapshot(  # type: ignore[assignment]
        symbol="DOGEUSDT",
        last_price=Decimal("0.04548"),
        mark_price=Decimal("0.04548"),
        source="realtime_drag_e2e",
        fetched_at=time.time(),
        max_age_sec=30.0,
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=3216)
    parser.add_argument("--root", type=Path, required=True)
    args = parser.parse_args()
    paths = _configure_env(args.root)
    _patch_market_last()
    ud = paths["ud"]
    import research_charts.hlm_manual_sim_lab_v1 as lab_mod
    import research_charts.hlm_setup_registry_v1 as reg_mod
    import research_charts.workspace_session as ws_mod
    from fastapi import Body, FastAPI, Query
    from fastapi.responses import HTMLResponse
    from fastapi.staticfiles import StaticFiles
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
    setup = "hlm-dogeusdt-realtime-drag-e2e"
    (ud / "hlm_symbol_setups.json").write_text(json.dumps({"DOGEUSDT": setup}), encoding="utf-8")
    reset_workspace_for_tests()

    app = FastAPI()
    app.mount("/static/research_trp", StaticFiles(directory=str(_DASHBOARD_ROOT / "static" / "research_trp")), name="trp")
    app.mount(
        "/static/js/research",
        StaticFiles(directory=str(_DASHBOARD_ROOT / "static" / "js" / "research")),
        name="js_research",
    )

    @app.get("/api/health")
    async def health():
        return {"ok": True, "e2e": "hlm_realtime_drag_price_display"}

    @app.post("/api/research/e2e/seed-prepared-hedge")
    async def seed_prepared(body: dict = Body(default_factory=dict)):
        global _SEED_OPEN_DRAWING_ID
        ws = get_workspace()
        open_px = float(body.get("hedge_open") or 0.04485)
        tp_px = float(body.get("hedge_tp") or 0.04408)
        limit_px = str(body.get("limit_price") or "0.0452")
        d_open = ws._trp["make_hline"](symbol="DOGEUSDT", price=open_px, created_on_timeframe="5m")
        ws.drawings.add_drawing(d_open)
        meta_open = {
            "hedge_schema_version": 1,
            "hedge_setup_id": setup,
            "hedge_action": "hedge_open_50",
            "trigger_direction": "down",
            "owner": "HLM_SIM",
            "execution_status": "DRAFT",
        }
        ws.drawings.update_drawing(ws._trp["dc_replace"](d_open, metadata=meta_open))
        d_tp = ws._trp["make_hline"](symbol="DOGEUSDT", price=tp_px, created_on_timeframe="5m")
        ws.drawings.add_drawing(d_tp)
        meta_tp = {
            "hedge_schema_version": 1,
            "hedge_setup_id": setup,
            "hedge_action": "hedge_close_25",
            "trigger_direction": "down",
            "owner": "HLM_SIM",
        }
        ws.drawings.update_drawing(ws._trp["dc_replace"](d_tp, metadata=meta_tp))
        ws.persist_drawings()
        sym = "DOGEUSDT"
        prep = live_prepare(
            ws,
            {
                "symbol": sym,
                "planned_long_qty": "400",
                "entry_type": "Limit",
                "limit_price": limit_px,
            },
        )
        preview = prep.get("preview") or load_preview(sym, f"{setup}-live", root=resolve_live_preview_dir())
        if preview:
            for line in preview.get("action_lines") or []:
                if line.get("hedge_action") == "hedge_open_50":
                    line["sim_drawing_id"] = d_open.drawing_id
                if line.get("hedge_action") == "hedge_close_25":
                    line["sim_drawing_id"] = d_tp.drawing_id
            save_preview(preview, root=resolve_live_preview_dir())
        _SEED_OPEN_DRAWING_ID = d_open.drawing_id
        return {
            "ok": True,
            "hedge_setup_id": setup,
            "open_drawing_id": d_open.drawing_id,
            "tp_drawing_id": d_tp.drawing_id,
            "preview_revision": preview.get("revision") if preview else None,
        }

    @app.post("/api/research/e2e/parent-handle-drawing-event")
    async def parent_handle(body: dict = Body(default_factory=dict)):
        from fastapi.responses import JSONResponse

        from research_charts.hlm_hedge_schema_v1 import HlmHedgeValidationError

        ws = get_workspace()
        DRAG_TRACE.append(dict(body))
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
                sim_did = (
                    str(meta.get("drawing_id") or body.get("sim_drawing_id") or _SEED_OPEN_DRAWING_ID or "").strip()
                )
                drag_body = {
                    "symbol": sym,
                    "trigger_price": body.get("price"),
                    "overlay_id": oid,
                    "revision": live_flags.get("revision"),
                    "live_line_ref": meta.get("live_line_ref"),
                    "sim_drawing_id": sim_did or None,
                    "hedge_action": meta.get("hedge_action") or "hedge_open_50",
                }
                preview = load_preview(sym, f"{setup}-live", root=resolve_live_preview_dir())
                from research_charts.hlm_live_preview_drag_v1 import preview_drag_update_price

                if preview:
                    if _SEED_OPEN_DRAWING_ID:
                        for line in preview.get("action_lines") or []:
                            if str(line.get("hedge_action") or "") == "hedge_open_50":
                                line["sim_drawing_id"] = _SEED_OPEN_DRAWING_ID
                        save_preview(preview, root=resolve_live_preview_dir())
                    out = preview_drag_update_price(
                        ws,
                        preview,
                        drag_body,
                        preview_root=resolve_live_preview_dir(),
                    )
                    if out.get("ok") and _SEED_OPEN_DRAWING_ID and out.get("preview"):
                        patched = dict(out["preview"])
                        for line in patched.get("action_lines") or []:
                            if str(line.get("hedge_action") or "") == "hedge_open_50":
                                line["sim_drawing_id"] = _SEED_OPEN_DRAWING_ID
                        save_preview(patched, root=resolve_live_preview_dir())
                        out["preview"] = patched
                else:
                    out = live_drag(ws, drag_body)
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
        return {"ok": True, "events": DRAG_TRACE[-40:]}

    @app.get("/api/research/hlm/live/preview")
    async def preview_get(symbol: str = Query(...)):
        ws = get_workspace()
        return live_get({"symbol": symbol}, session=ws)

    @app.get("/e2e/realtime-drag-parent.html")
    async def parent_html():
        return HTMLResponse(
            """<!doctype html><html><body style="margin:0;font-family:sans-serif">
<div id="hlm-box" style="padding:8px;border-bottom:1px solid #ccc">
  <div>Hedge Open: <span id="hlmHedgeOpenPx">—</span></div>
  <div>Hedge TP: <span id="hlmHedgeTpPx">—</span></div>
  <div>Long Limit: <input id="hlmTradeLimitPrice" value="0.0452" /></div>
  <div id="hlmOpsBlockers">—</div>
  <div id="hlmLiveValidationReasons">—</div>
  <div id="hlmLiveSyncStatus">—</div>
</div>
<iframe id="pane" src="/static/research_trp/pane.html" style="width:100%;height:640px;border:0"></iframe>
<script src="/static/js/research/hlm_hedge_manager_v1.js?v=hlm-realtime-drag-price-display-v1"></script>
<script>
window.__RESEARCH_HLM_LIVE_PREVIEW_ENABLED = true;
window.__HLM_LIVE_PREVIEW_ACTIVE = true;
window.__RESEARCH_HLM_REAL_START_ALLOWED = true;
window.__researchRoundPriceToTick = function(p){ return Math.round(Number(p)*1e5)/1e5; };
window.__researchFormatTradePrice = function(p){ return Number(p).toFixed(5); };
const liveFlags = { active: true, revision: 0 };
function handleDrawingPayload(data) {
  if (!data || !window.HlmHedgeManager) return;
  if (data.type === "drag_start") {
    const role = HlmHedgeManager.resolveTradingDragRoleFromEvent(data);
    if (role) HlmHedgeManager.beginLiveDragPriceDisplay({ sym: data.symbol, role, price: data.price, overlayId: data.overlay_id });
    return;
  }
  if (data.type === "drag_move") {
    const role = HlmHedgeManager.resolveTradingDragRoleFromEvent(data);
    if (role) HlmHedgeManager.updateLiveDragPriceDisplay(data.symbol, role, data.price);
    return;
  }
  if (data.type !== "drag") return;
  const role = HlmHedgeManager.resolveTradingDragRoleFromEvent(data);
  if (role) HlmHedgeManager.setLiveDragPending(data.symbol, role, data.price);
  const body = Object.assign({}, data, { live_preview_flags: liveFlags });
  fetch("/api/research/e2e/parent-handle-drawing-event", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  }).then(async (r) => {
    const j = await r.json().catch(() => ({}));
    if (r.ok && j.preview) {
      HlmHedgeManager.renderLivePreviewState({ preview: j.preview, validation: j.validation || {} });
      if (j.preview.revision) liveFlags.revision = j.preview.revision;
      window.__e2eLastDragOk = true;
    } else {
      const rev = j.revert_price || null;
      const msg = HlmHedgeManager.hlmDragRejectMessage(j, j.message || "");
      HlmHedgeManager.rejectLiveDragPriceDisplay(msg, rev, data.symbol);
      window.__e2eLastDragOk = false;
      window.__e2eLastDragReject = msg;
    }
  });
}
window.addEventListener("message", (ev) => {
  if (!ev.data || ev.data.type !== "drawing_event") return;
  handleDrawingPayload(ev.data.payload);
});
const iframe = document.getElementById("pane");
iframe.onload = () => {
  const w = iframe.contentWindow;
  w.bridge = {
    on_drawing_event(blob) {
      const data = typeof blob === "string" ? JSON.parse(blob) : blob;
      handleDrawingPayload(data);
    },
  };
  w.__RESEARCH_HLM_LIVE_PREVIEW_ENABLED = true;
  w.__HLM_LIVE_PREVIEW_ACTIVE = true;
  w.__researchRoundPriceToTick = window.__researchRoundPriceToTick;
  w.__researchFormatTradePrice = window.__researchFormatTradePrice;
};
window.__e2eSetPreviewRevision = (rev) => { liveFlags.revision = rev; };
</script></body></html>"""
        )

    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning")


if __name__ == "__main__":
    main()