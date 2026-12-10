/**
 * Test-only helpers for HLM consolidated browser acceptance (Phase 2A.2).
 */
import fs from "node:fs";
import { execSync } from "node:child_process";
import {
  SYM,
  amendLogLen,
  api,
  countExitKind,
  normPrice5,
  overlayExitByKind,
  pointerDragPrice,
  sleep,
} from "./hlm_separation_p6b_original_dashboard_browser_e2e.mjs";

export const STALE_PREVIEW_TP = "0.0492";
export const INCIDENT_TP_DRAWING = 0.04938;

export function resolveConsolidatedRuns(envVal) {
  if (envVal === undefined || envVal === "") {
    return { runs: 2, legacy: true };
  }
  const n = Number(envVal);
  if (!Number.isFinite(n) || !Number.isInteger(n) || n < 1 || n > 8) {
    throw new Error(`invalid HLM_PERSISTENT_SYNC_BUSY_RUNS: ${envVal}`);
  }
  if (n === 1) return { runs: 1, legacy: false };
  return { runs: Math.max(2, n), legacy: n === 2 };
}

export function tickDecimalPlaces(tickSize) {
  if (!tickSize || Number(tickSize) <= 0) return 6;
  const s = `${Number(tickSize)}`.includes(".")
    ? parseFloat(tickSize).toFixed(18).replace(/0+$/, "").replace(/\.$/, "")
    : String(tickSize);
  const parts = s.split(".");
  return parts.length > 1 ? parts[1].length : 0;
}

export function roundPriceToTick(price, tickSize) {
  if (price == null || price === "") return null;
  const px = Number(price);
  if (!Number.isFinite(px)) return null;
  const ts = Number(tickSize);
  if (!ts || ts <= 0) return Number(px.toFixed(6));
  const dec = tickDecimalPlaces(ts);
  return Number((Math.round(px / ts) * ts).toFixed(dec));
}

export function pricesEqualTick(a, b, tickSize) {
  const ra = roundPriceToTick(a, tickSize);
  const rb = roundPriceToTick(b, tickSize);
  if (ra == null || rb == null) return false;
  return ra === rb;
}

export function gateTri(pass, evidence) {
  if (pass === true) return { status: "PASS", pass: true, evidence };
  if (pass === false) return { status: "FAIL", pass: false, evidence };
  return { status: "NOT_TESTED", pass: false, evidence };
}

export function mergeGateTri(entries) {
  if (!entries.length) return gateTri(null, { reason: "no_entries" });
  const st = entries.map((e) => e.status);
  if (st.every((s) => s === "PASS")) return { status: "PASS", pass: true, entries };
  if (st.some((s) => s === "FAIL")) return { status: "FAIL", pass: false, entries };
  return { status: "NOT_TESTED", pass: false, entries };
}

export async function fetchInstrumentMeta(base) {
  const body = (await api(base, "GET", `/api/research/hlm/instrument?symbol=${SYM}`)).body || {};
  if (body.status === "ok" && body.tick_size) {
    return { tick_size: String(body.tick_size), source: "hlm_instrument_api", raw: body };
  }
  return { tick_size: "0.00001", source: "e2e_fallback_doge", raw: body };
}

export async function readProductionBridgeState(page) {
  return page.evaluate(() => {
    if (typeof window.__researchReadPaneBridgeState === "function") {
      return window.__researchReadPaneBridgeState();
    }
    const fr = document.querySelector(".trp-pane iframe");
    const w = fr && fr.contentWindow;
    return {
      ok: !!(w && w.bridge && typeof w.bridge.on_drawing_event === "function"),
      bridge_generation: w ? w.__HLM_PANE_BRIDGE_GENERATION : null,
      has_dispatch: w ? typeof w.__HLM_PANE_DRAWING_DISPATCH === "function" : false,
    };
  });
}

export function dragPostsForKind(drawingPosts, kindSubstr) {
  return drawingPosts.filter((r) => {
    try {
      const p = JSON.parse(r.post || "{}");
      return p.type === "drag" && String(p.overlay_id || "").includes(kindSubstr);
    } catch (e) {
      return false;
    }
  });
}

export function amendRowsForOrder(amendLog, orderId, sinceIdx = 0) {
  return (amendLog || []).slice(sinceIdx).filter(
    (a) => String(a.orderId) === String(orderId) && !a.e2e_rejected
  );
}

export function physicalAmendGate(ev) {
  if (!ev || ev.amend_delta !== 1 || !(ev.amend_rows || []).length) return false;
  const apiRow = ev.api_amend || {};
  if (apiRow.error === "trigger_already_crossed" || apiRow.reason === "trigger_already_crossed") return false;
  if (apiRow.blocked === true && apiRow.error === "trigger_already_crossed") return false;
  if (apiRow.ok === false) return false;
  return true;
}

export async function waitAutonomousChartKinds(page, base, timeoutMs = 180000) {
  const t0 = Date.now();
  let lastDiag = null;
  while (Date.now() - t0 < timeoutMs) {
    const composed = (await api(base, "GET", `/api/research/overlays?symbol=${SYM}&timeframe=5m`)).body.overlays || [];
    const serverTp = countExitKind(composed, "hedge_close_25_real").length;
    const serverRh = countExitKind(composed, "re_hedge_real").length;
    const state = await page.evaluate(() => {
      const kinds =
        typeof window.__p6dRegistryKinds === "function" ? window.__p6dRegistryKinds() || {} : {};
      if (!Object.keys(kinds).length) {
        const fr = document.querySelector(".trp-pane iframe");
        const w = fr && fr.contentWindow;
        const list = w && w.chartApi && w.chartApi.listOverlays ? w.chartApi.listOverlays() : [];
        list.forEach((o) => {
          const k = (o.metadata || {}).hlm_exit_kind || (o.metadata || {}).hedge_action || o.id;
          kinds[k] = (kinds[k] || 0) + 1;
        });
      }
      return { kinds, sync: document.getElementById("hlmSyncStatus")?.textContent };
    });
    lastDiag = { serverTp, serverRh, state, elapsed_ms: Date.now() - t0 };
    const tp = (state.kinds.hedge_close_25_real || 0) >= 1;
    const rh = (state.kinds.re_hedge_real || 0) >= 1;
    if (tp && rh) return Object.assign(state, { serverTp, serverRh });
    await sleep(900);
  }
  throw new Error("autonomous_overlay_wait_timeout:" + JSON.stringify(lastDiag || {}));
}

export async function readChartExitDrawingPrice(page, exitKind) {
  return page.evaluate((kind) => {
    const fr = document.querySelector(".trp-pane iframe");
    const w = fr && fr.contentWindow;
    if (!w || !w.chartApi) return null;
    if (typeof w.chartApi.hlmExitHandleForKind === "function") {
      const hit = w.chartApi.hlmExitHandleForKind(kind);
      if (hit && hit.price != null) return Number(hit.price);
    }
    const list = w.chartApi.listOverlays ? w.chartApi.listOverlays() : [];
    const ov = list.find((o) => (o.metadata || {}).hlm_exit_kind === kind);
    if (!ov) return null;
    return ov.price != null ? Number(ov.price) : Number(ov.options?.price);
  }, exitKind);
}

export async function readPreviewActionLines(page) {
  return page.evaluate(() => {
    const lines = window.__HLM_LIVE_LAST_PREVIEW?.action_lines || [];
    const out = {};
    for (const l of lines) {
      if (l?.hedge_action) {
        out[l.hedge_action] = {
          trigger_price_exchange: l.trigger_price_exchange,
          trigger_price_raw: l.trigger_price_raw,
          sim_drawing_id: l.sim_drawing_id,
          authoritative_price_source: l.authoritative_price_source,
        };
      }
    }
    return out;
  });
}

function tpFromExchangeInspect(ex) {
  const posts = ex.trading_stop_posts || [];
  const last = posts[posts.length - 1];
  if (last?.takeProfit != null) return String(last.takeProfit);
  const rows = ex.conditional_tail || ex.conditional || [];
  const tp = rows.find(
    (r) => r.submitted_take_profit || r.takeProfit != null || r.stopOrderType === "TakeProfit"
  );
  if (!tp) return null;
  return String(tp.submitted_take_profit ?? tp.triggerPrice ?? tp.takeProfit ?? "");
}

function conditionalByOrderId(ex, orderId) {
  const rows = ex.conditional_tail || ex.conditional || [];
  return rows.find((r) => String(r.orderId) === String(orderId)) || null;
}

function outboundCreateForOrder(ex, orderId) {
  const posts = ex.order_create_posts || [];
  const hit = posts.find(
    (p) =>
      String(p.orderId) === String(orderId) ||
      String(p.result?.orderId) === String(orderId) ||
      String(p.triggerPrice || "") !== ""
  );
  if (hit) return hit;
  return null;
}

export async function measurePriceIntegrity(base, page, tickMeta) {
  const tick = tickMeta.tick_size;
  const snap = (await api(base, "GET", "/api/research/e2e/session-snapshot")).body;
  const omap = snap.order_map || {};
  const ex = (await api(base, "GET", "/api/research/e2e/exchange-inspect")).body;
  const preview = await readPreviewActionLines(page);

  const tpRow = Object.values(omap).find((r) => r?.hedge_action === "hedge_close_25" && r.order_id);
  const hoRow = Object.values(omap).find((r) => r?.hedge_action === "hedge_open_50" && r.order_id);
  const rhRow = Object.values(omap).find((r) => r?.hedge_action === "re_hedge_50" && r.order_id);

  const chartTp = await readChartExitDrawingPrice(page, "hedge_close_25_real");
  const chartHo = await readChartExitDrawingPrice(page, "hedge_open_real");
  const chartRh = await readChartExitDrawingPrice(page, "re_hedge_real");

  const submittedTp = tpFromExchangeInspect(ex);
  const condHo = hoRow ? conditionalByOrderId(ex, hoRow.order_id) : null;
  const condRh = rhRow ? conditionalByOrderId(ex, rhRow.order_id) : null;
  const submittedHo = condHo?.triggerPrice != null ? String(condHo.triggerPrice) : null;
  const submittedRh = condRh?.triggerPrice != null ? String(condRh.triggerPrice) : null;

  const expectedTp = roundPriceToTick(chartTp, tick);
  const expectedHo = roundPriceToTick(chartHo, tick);
  const expectedRh = roundPriceToTick(chartRh, tick);

  const tradingStopLast = (ex.trading_stop_posts || []).slice(-1)[0] || null;

  const records = {
    instrument: tickMeta,
    partial_tp: {
      chart_drawing_price: chartTp,
      preview_price_exchange: preview.hedge_close_25?.trigger_price_exchange ?? null,
      expected_tick_normalized: expectedTp,
      submitted_exchange_price: submittedTp,
      trading_stop_post: tradingStopLast,
      order_map: tpRow || null,
      stale_preview_marker: STALE_PREVIEW_TP,
    },
    hedge_open: {
      chart_drawing_price: chartHo,
      preview_price_exchange: preview.hedge_open_50?.trigger_price_exchange ?? null,
      expected_tick_normalized: expectedHo,
      submitted_exchange_price: submittedHo,
      outbound_create: hoRow ? outboundCreateForOrder(ex, hoRow.order_id) : null,
      conditional_row: condHo,
      order_map: hoRow || null,
    },
    re_hedge: {
      chart_drawing_price: chartRh,
      preview_price_exchange: preview.re_hedge_50?.trigger_price_exchange ?? null,
      expected_tick_normalized: expectedRh,
      submitted_exchange_price: submittedRh,
      outbound_create: rhRow ? outboundCreateForOrder(ex, rhRow.order_id) : null,
      conditional_row: condRh,
      order_map: rhRow || null,
    },
  };

  const gates = {
    HEDGE_OPEN_SUBMIT_PRICE_PASS: gateTri(
      chartHo != null && submittedHo != null && pricesEqualTick(submittedHo, chartHo, tick),
      records.hedge_open
    ),
    PARTIAL_TP_SUBMIT_PRICE_PASS: gateTri(
      chartTp != null && submittedTp != null && pricesEqualTick(submittedTp, chartTp, tick),
      records.partial_tp
    ),
    REHEDGE_SUBMIT_PRICE_PASS: gateTri(
      chartRh != null && submittedRh != null && pricesEqualTick(submittedRh, chartRh, tick),
      records.re_hedge
    ),
    EXCHANGE_TICK_NORMALIZATION_PASS: gateTri(
      [records.partial_tp, records.hedge_open, records.re_hedge].every(
        (r) =>
          r.chart_drawing_price != null &&
          r.submitted_exchange_price != null &&
          pricesEqualTick(r.submitted_exchange_price, r.expected_tick_normalized, tick)
      ),
      { tick_size: tick }
    ),
    STALE_PREVIEW_PROTECTION_PASS: gateTri(
      submittedTp != null &&
        normPrice5(submittedTp) !== normPrice5(STALE_PREVIEW_TP) &&
        chartTp != null &&
        pricesEqualTick(submittedTp, chartTp, tick),
      {
        submitted_tp: submittedTp,
        stale_marker: STALE_PREVIEW_TP,
        chart_tp: chartTp,
      }
    ),
    REHEDGE_ACTUAL_ORDER_SUBMITTED_PASS: gateTri(
      !!(rhRow && rhRow.order_id && submittedRh != null),
      records.re_hedge
    ),
  };

  gates.DRAWING_SUBMIT_PRICE_INTEGRITY_PASS = mergeGateTri([
    gates.HEDGE_OPEN_SUBMIT_PRICE_PASS,
    gates.PARTIAL_TP_SUBMIT_PRICE_PASS,
    gates.REHEDGE_SUBMIT_PRICE_PASS,
    gates.EXCHANGE_TICK_NORMALIZATION_PASS,
    gates.STALE_PREVIEW_PROTECTION_PASS,
    gates.REHEDGE_ACTUAL_ORDER_SUBMITTED_PASS,
  ]);

  return { records, gates };
}

export async function waitTpOrderOverlayConvergence(base, tpOid, amend0, expectedPrice, timeoutMs = 20000) {
  const want = normPrice5(expectedPrice);
  const deadline = Date.now() + timeoutMs;
  let last = null;
  while (Date.now() < deadline) {
    const amendFinal = (await api(base, "GET", "/api/research/e2e/exchange-inspect")).body.amend_log || [];
    const tpAmendLast = amendRowsForOrder(amendFinal, tpOid, amend0).slice(-1)[0];
    const tpOv = await overlayExitByKind(base, "hedge_close_25_real");
    const snap = (await api(base, "GET", "/api/research/e2e/session-snapshot")).body;
    const omap = snap.order_map || {};
    const tpMap = Object.values(omap).find((r) => r?.hedge_action === "hedge_close_25" && r?.order_id === tpOid);
    const backendPx =
      tpAmendLast?.triggerPrice ?? tpMap?.confirmed_trigger_price ?? null;
    last = {
      overlay_price: tpOv?.price,
      amend_trigger: tpAmendLast?.triggerPrice,
      backend_confirmed: tpMap?.confirmed_trigger_price,
    };
    const overlayOk = tpOv && normPrice5(tpOv.price) === want;
    const backendOk = backendPx != null && normPrice5(backendPx) === want;
    if (overlayOk && backendOk) return { ok: true, ...last };
    await api(base, "POST", "/api/research/e2e/worker-tick", {});
    await sleep(500);
  }
  return { ok: false, ...last };
}

export async function runExitDragAudit(page, pane, base, drawingPosts, drawingEventCaptures, opts) {
  const {
    label,
    exitKind,
    fromPx,
    toPx,
    orderId,
    amendBase,
    kindSubstr,
  } = opts;
  const postsBefore = drawingPosts.length;
  const capsBefore = drawingEventCaptures.length;
  const bridgeAtDrag = await readProductionBridgeState(page);
  const drag = await pointerDragPrice(page, pane, base, fromPx, toPx, { exitKind, settleMs: 2200 });
  await sleep(900);
  const amendLog = (await api(base, "GET", "/api/research/e2e/exchange-inspect")).body.amend_log || [];
  const postsAfter = dragPostsForKind(drawingPosts.slice(postsBefore), kindSubstr);
  const capAfter = drawingEventCaptures.slice(capsBefore);
  const respForDrag =
    capAfter.find((r) => {
      const b = r.body || {};
      if (kindSubstr.includes("hedge_close_25")) return b.real_partial_tp_amend;
      return b.real_rehedge_amend || b.real_hedge_stop_amend;
    }) || capAfter[capAfter.length - 1];
  const amendBody =
    kindSubstr.includes("hedge_close_25")
      ? respForDrag?.body?.real_partial_tp_amend
      : respForDrag?.body?.real_rehedge_amend || respForDrag?.body?.real_hedge_stop_amend;
  const amendRows = amendRowsForOrder(amendLog, orderId, amendBase);
  return {
    label,
    exitKind,
    drag,
    bridge: bridgeAtDrag,
    drag_post_count: postsAfter.length,
    amend_delta: amendRows.length,
    amend_rows: amendRows,
    api_amend: amendBody,
    post_payload: postsAfter[0] ? JSON.parse(postsAfter[0].post) : null,
  };
}

export function attachAutonomousNetworkListeners(page, audit) {
  page.on("request", (req) => {
    if (req.method() === "POST" && req.url().includes("/api/research/drawings/event")) {
      audit.drawingPosts.push({ url: req.url(), post: req.postData(), t: Date.now() });
    }
    if (req.url().includes("/api/research/overlays")) {
      audit.overlayRequests.push({ url: req.url(), t: Date.now() });
    }
  });
  page.on("response", async (resp) => {
    const u = resp.url();
    if (!u.includes("/api/research/drawings/event")) return;
    let body = null;
    try {
      body = await resp.json();
    } catch (e) {
      body = { _parse_error: String(e) };
    }
    audit.drawingEventCaptures.push({ status: resp.status(), url: u, body, t: Date.now() });
  });
}

export function readResourceSnapshot(startMs, browserSessions) {
  const snap = {
    wall_duration_sec: Math.round((Date.now() - startMs) / 1000),
    browser_session_count: browserSessions,
    memory_pressure: null,
    cgroup: null,
    oom_scan: null,
  };
  try {
    snap.memory_pressure = fs.readFileSync("/proc/pressure/memory", "utf8").trim();
  } catch (e) {
    snap.memory_pressure = String(e);
  }
  try {
    const line = fs.readFileSync("/proc/self/cgroup", "utf8").trim().split("\n").pop() || "";
    const m = line.match(/0::(.+)/);
    if (m) {
      const dir = `/sys/fs/cgroup${m[1]}`;
      const peak = fs.readFileSync(`${dir}/memory.peak`, "utf8").trim();
      const max = fs.readFileSync(`${dir}/memory.max`, "utf8").trim();
      const cur = fs.readFileSync(`${dir}/memory.current`, "utf8").trim();
      snap.cgroup = {
        path: dir,
        memory_peak_bytes: peak,
        memory_max_bytes: max,
        memory_current_bytes: cur,
      };
    }
  } catch (e) {
    snap.cgroup = { error: String(e) };
  }
  try {
    snap.oom_scan = execSync(
      'journalctl -k --since "15 min ago" 2>/dev/null | grep -iE "oom|killed process" | tail -5 || true',
      { encoding: "utf8", timeout: 3000 }
    ).trim();
  } catch (e) {
    snap.oom_scan = null;
  }
  return snap;
}

export async function amendLogLenExported(base) {
  return amendLogLen(base);
}